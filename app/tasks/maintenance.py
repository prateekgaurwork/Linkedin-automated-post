import logging
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import and_

from ..celery_app import celery_app
from ..database import SessionLocal
from ..models import (
    RawContent, AIAnalysis, SelectedPost, PostedHistory, 
    PerformanceMetrics, LearningInsight, SystemLog, Opportunity
)
from ..config import settings

logger = logging.getLogger(__name__)


def log_system_event(db: Session, level: str, component: str, message: str, error_details: dict = None):
    """Log system events to database"""
    log_entry = SystemLog(
        log_level=level,
        component=component,
        message=message,
        error_details=error_details
    )
    db.add(log_entry)
    db.commit()


@celery_app.task(bind=True)
def cleanup_old_data(self):
    """Clean up old data to maintain database performance"""
    db = SessionLocal()
    
    try:
        cleanup_stats = {
            'raw_content_deleted': 0,
            'ai_analysis_deleted': 0,
            'performance_metrics_deleted': 0,
            'system_logs_deleted': 0,
            'old_insights_deleted': 0
        }
        
        # Clean up raw content older than 90 days (keep only analyzed content)
        ninety_days_ago = datetime.utcnow() - timedelta(days=90)
        
        old_raw_content = db.query(RawContent).filter(
            and_(
                RawContent.scraped_at < ninety_days_ago,
                ~RawContent.id.in_(
                    db.query(AIAnalysis.content_id)
                )
            )
        ).all()
        
        for content in old_raw_content:
            db.delete(content)
            cleanup_stats['raw_content_deleted'] += 1
        
        # Clean up AI analysis for content that wasn't selected (older than 30 days)
        thirty_days_ago = datetime.utcnow() - timedelta(days=30)
        
        old_ai_analysis = db.query(AIAnalysis).filter(
            and_(
                AIAnalysis.analyzed_at < thirty_days_ago,
                AIAnalysis.passed_quality_gate == False,
                ~AIAnalysis.id.in_(
                    db.query(SelectedPost.analysis_id)
                )
            )
        ).all()
        
        for analysis in old_ai_analysis:
            db.delete(analysis)
            cleanup_stats['ai_analysis_deleted'] += 1
        
        # Clean up detailed performance metrics older than 180 days (keep daily summaries)
        six_months_ago = datetime.utcnow() - timedelta(days=180)
        
        old_performance_metrics = db.query(PerformanceMetrics).filter(
            and_(
                PerformanceMetrics.checked_at < six_months_ago,
                PerformanceMetrics.hours_since_post < 72  # Keep final metrics
            )
        ).all()
        
        for metric in old_performance_metrics:
            db.delete(metric)
            cleanup_stats['performance_metrics_deleted'] += 1
        
        # Clean up system logs older than 30 days (except errors)
        old_system_logs = db.query(SystemLog).filter(
            and_(
                SystemLog.created_at < thirty_days_ago,
                SystemLog.log_level != 'ERROR'
            )
        ).all()
        
        for log in old_system_logs:
            db.delete(log)
            cleanup_stats['system_logs_deleted'] += 1
        
        # Clean up inactive learning insights older than 7 days
        week_ago = datetime.utcnow() - timedelta(days=7)
        
        old_insights = db.query(LearningInsight).filter(
            and_(
                LearningInsight.created_at < week_ago,
                LearningInsight.active == False
            )
        ).all()
        
        for insight in old_insights:
            db.delete(insight)
            cleanup_stats['old_insights_deleted'] += 1
        
        db.commit()
        
        total_deleted = sum(cleanup_stats.values())
        
        log_system_event(db, "INFO", "maintenance", 
                        f"Cleanup completed: deleted {total_deleted} old records", cleanup_stats)
        
        return {
            "status": "success",
            "cleanup_stats": cleanup_stats,
            "total_deleted": total_deleted
        }
        
    except Exception as e:
        logger.error(f"Data cleanup failed: {str(e)}")
        log_system_event(db, "ERROR", "maintenance", 
                        f"Data cleanup failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()


@celery_app.task(bind=True)
def database_health_check(self):
    """Perform database health check and optimization"""
    db = SessionLocal()
    
    try:
        health_stats = {
            'total_raw_content': 0,
            'total_ai_analysis': 0,
            'total_posted_history': 0,
            'total_performance_metrics': 0,
            'total_opportunities': 0,
            'database_size_mb': 0,
            'oldest_content_days': 0,
            'newest_content_hours': 0
        }
        
        # Count records in each table
        health_stats['total_raw_content'] = db.query(RawContent).count()
        health_stats['total_ai_analysis'] = db.query(AIAnalysis).count()
        health_stats['total_posted_history'] = db.query(PostedHistory).count()
        health_stats['total_performance_metrics'] = db.query(PerformanceMetrics).count()
        health_stats['total_opportunities'] = db.query(Opportunity).count()
        
        # Check content age
        oldest_content = db.query(RawContent).order_by(RawContent.scraped_at).first()
        newest_content = db.query(RawContent).order_by(RawContent.scraped_at.desc()).first()
        
        if oldest_content:
            health_stats['oldest_content_days'] = (datetime.utcnow() - oldest_content.scraped_at).days
        
        if newest_content:
            health_stats['newest_content_hours'] = (datetime.utcnow() - newest_content.scraped_at).total_seconds() / 3600
        
        # Check for potential issues
        issues = []
        
        if health_stats['total_raw_content'] > 10000:
            issues.append("High number of raw content records - consider cleanup")
        
        if health_stats['newest_content_hours'] > 6:
            issues.append("No new content scraped in last 6 hours - check scrapers")
        
        if health_stats['total_performance_metrics'] > 5000:
            issues.append("High number of performance metrics - consider archiving")
        
        # Log health check results
        if issues:
            log_system_event(db, "WARNING", "maintenance", 
                            f"Database health check found {len(issues)} issues", 
                            {"issues": issues, "stats": health_stats})
        else:
            log_system_event(db, "INFO", "maintenance", 
                            "Database health check passed", health_stats)
        
        return {
            "status": "success",
            "health_stats": health_stats,
            "issues": issues,
            "health_score": max(0, 100 - len(issues) * 20)
        }
        
    except Exception as e:
        logger.error(f"Database health check failed: {str(e)}")
        log_system_event(db, "ERROR", "maintenance", 
                        f"Database health check failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()


@celery_app.task(bind=True)
def generate_system_report(self):
    """Generate comprehensive system performance report"""
    db = SessionLocal()
    
    try:
        # Get data for last 7 days
        week_ago = datetime.utcnow() - timedelta(days=7)
        
        report = {
            'report_period': '7_days',
            'generated_at': datetime.utcnow().isoformat(),
            'content_pipeline': {},
            'posting_performance': {},
            'engagement_metrics': {},
            'opportunities': {},
            'system_health': {}
        }
        
        # Content pipeline metrics
        content_scraped = db.query(RawContent).filter(
            RawContent.scraped_at >= week_ago
        ).count()
        
        content_analyzed = db.query(AIAnalysis).filter(
            AIAnalysis.analyzed_at >= week_ago
        ).count()
        
        content_quality_passed = db.query(AIAnalysis).filter(
            and_(
                AIAnalysis.analyzed_at >= week_ago,
                AIAnalysis.passed_quality_gate == True
            )
        ).count()
        
        report['content_pipeline'] = {
            'content_scraped': content_scraped,
            'content_analyzed': content_analyzed,
            'quality_gate_pass_rate': (content_quality_passed / content_analyzed * 100) if content_analyzed > 0 else 0,
            'analysis_efficiency': (content_analyzed / content_scraped * 100) if content_scraped > 0 else 0
        }
        
        # Posting performance
        posts_published = db.query(PostedHistory).filter(
            PostedHistory.posted_at >= week_ago
        ).count()
        
        # Get average performance metrics
        avg_metrics = db.query(
            db.func.avg(PerformanceMetrics.impressions).label('avg_impressions'),
            db.func.avg(PerformanceMetrics.engagement_rate).label('avg_engagement'),
            db.func.sum(PerformanceMetrics.reactions).label('total_reactions'),
            db.func.sum(PerformanceMetrics.comments).label('total_comments'),
            db.func.sum(PerformanceMetrics.shares).label('total_shares')
        ).join(
            PostedHistory, PerformanceMetrics.posted_history_id == PostedHistory.id
        ).filter(
            PostedHistory.posted_at >= week_ago
        ).first()
        
        report['posting_performance'] = {
            'posts_published': posts_published,
            'avg_impressions': float(avg_metrics.avg_impressions or 0),
            'avg_engagement_rate': float(avg_metrics.avg_engagement or 0),
            'total_reactions': int(avg_metrics.total_reactions or 0),
            'total_comments': int(avg_metrics.total_comments or 0),
            'total_shares': int(avg_metrics.total_shares or 0)
        }
        
        # Opportunities
        opportunities_found = db.query(Opportunity).filter(
            Opportunity.flagged_at >= week_ago
        ).count()
        
        job_opportunities = db.query(Opportunity).filter(
            and_(
                Opportunity.flagged_at >= week_ago,
                Opportunity.opportunity_type == 'job_inquiry'
            )
        ).count()
        
        report['opportunities'] = {
            'total_opportunities': opportunities_found,
            'job_opportunities': job_opportunities,
            'opportunity_rate': (opportunities_found / posts_published) if posts_published > 0 else 0
        }
        
        # System health
        error_logs = db.query(SystemLog).filter(
            and_(
                SystemLog.created_at >= week_ago,
                SystemLog.log_level == 'ERROR'
            )
        ).count()
        
        total_logs = db.query(SystemLog).filter(
            SystemLog.created_at >= week_ago
        ).count()
        
        report['system_health'] = {
            'total_logs': total_logs,
            'error_logs': error_logs,
            'error_rate': (error_logs / total_logs * 100) if total_logs > 0 else 0,
            'uptime_score': max(0, 100 - error_logs * 5)
        }
        
        # Calculate overall system score
        pipeline_score = min(100, report['content_pipeline']['analysis_efficiency'])
        performance_score = min(100, report['posting_performance']['avg_engagement_rate'] * 20)
        health_score = report['system_health']['uptime_score']
        
        overall_score = (pipeline_score + performance_score + health_score) / 3
        report['overall_system_score'] = round(overall_score, 1)
        
        log_system_event(db, "INFO", "maintenance", 
                        f"System report generated: {overall_score:.1f}% overall score", report)
        
        return {
            "status": "success",
            "report": report
        }
        
    except Exception as e:
        logger.error(f"System report generation failed: {str(e)}")
        log_system_event(db, "ERROR", "maintenance", 
                        f"System report generation failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()