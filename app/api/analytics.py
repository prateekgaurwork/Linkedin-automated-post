# analytics module 
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc, func, and_
from typing import List, Optional
from datetime import datetime, timedelta

from ..database import get_db
from ..models import (
    PostedHistory, PerformanceMetrics, AIAnalysis, 
    SelectedPost, RawContent, LearningInsight, Opportunity
)

router = APIRouter()


@router.get("/dashboard")
async def get_dashboard_data(
    days: int = Query(30, ge=1, le=90),
    db: Session = Depends(get_db)
):
    """Get comprehensive dashboard analytics"""
    cutoff_date = datetime.utcnow() - timedelta(days=days)
    
    # Get basic metrics
    total_posts = db.query(PostedHistory).filter(PostedHistory.posted_at >= cutoff_date).count()
    
    # Get performance aggregates
    performance_agg = db.query(
        func.sum(PerformanceMetrics.impressions).label('total_impressions'),
        func.avg(PerformanceMetrics.engagement_rate).label('avg_engagement_rate'),
        func.sum(PerformanceMetrics.reactions).label('total_reactions'),
        func.sum(PerformanceMetrics.comments).label('total_comments'),
        func.sum(PerformanceMetrics.shares).label('total_shares')
    ).join(
        PostedHistory, PerformanceMetrics.posted_history_id == PostedHistory.id
    ).filter(
        PostedHistory.posted_at >= cutoff_date
    ).first()
    
    # Get opportunities
    total_opportunities = db.query(Opportunity).filter(
        Opportunity.flagged_at >= cutoff_date
    ).count()
    
    job_opportunities = db.query(Opportunity).filter(
        and_(
            Opportunity.flagged_at >= cutoff_date,
            Opportunity.opportunity_type == 'job_inquiry'
        )
    ).count()
    
    # Get content pipeline metrics
    content_scraped = db.query(RawContent).filter(
        RawContent.scraped_at >= cutoff_date
    ).count()
    
    content_analyzed = db.query(AIAnalysis).filter(
        AIAnalysis.analyzed_at >= cutoff_date
    ).count()
    
    quality_passed = db.query(AIAnalysis).filter(
        and_(
            AIAnalysis.analyzed_at >= cutoff_date,
            AIAnalysis.passed_quality_gate == True
        )
    ).count()
    
    return {
        "period_days": days,
        "overview": {
            "total_posts": total_posts,
            "total_impressions": int(performance_agg.total_impressions or 0),
            "avg_engagement_rate": round(float(performance_agg.avg_engagement_rate or 0), 2),
            "total_reactions": int(performance_agg.total_reactions or 0),
            "total_comments": int(performance_agg.total_comments or 0),
            "total_shares": int(performance_agg.total_shares or 0),
            "total_opportunities": total_opportunities,
            "job_opportunities": job_opportunities
        },
        "content_pipeline": {
            "content_scraped": content_scraped,
            "content_analyzed": content_analyzed,
            "quality_passed": quality_passed,
            "analysis_efficiency": round((content_analyzed / content_scraped * 100) if content_scraped > 0 else 0, 1),
            "quality_pass_rate": round((quality_passed / content_analyzed * 100) if content_analyzed > 0 else 0, 1)
        },
        "success_metrics": {
            "avg_impressions_per_post": round((performance_agg.total_impressions or 0) / total_posts if total_posts > 0 else 0),
            "posts_over_10k_impressions": 0,  # Would need additional query
            "posts_over_3_percent_engagement": 0,  # Would need additional query
            "opportunity_rate": round((total_opportunities / total_posts) if total_posts > 0 else 0, 2)
        }
    }


@router.get("/performance-trends")
async def get_performance_trends(
    days: int = Query(30, ge=7, le=90),
    db: Session = Depends(get_db)
):
    """Get performance trends over time"""
    cutoff_date = datetime.utcnow() - timedelta(days=days)
    
    # Get daily performance data
    daily_performance = db.query(
        func.date(PostedHistory.posted_at).label('date'),
        func.count(PostedHistory.id).label('posts_count'),
        func.avg(PerformanceMetrics.impressions).label('avg_impressions'),
        func.avg(PerformanceMetrics.engagement_rate).label('avg_engagement_rate'),
        func.sum(PerformanceMetrics.reactions).label('total_reactions'),
        func.sum(PerformanceMetrics.comments).label('total_comments'),
        func.sum(PerformanceMetrics.shares).label('total_shares')
    ).join(
        PerformanceMetrics, PostedHistory.id == PerformanceMetrics.posted_history_id
    ).filter(
        PostedHistory.posted_at >= cutoff_date
    ).group_by(
        func.date(PostedHistory.posted_at)
    ).order_by(
        func.date(PostedHistory.posted_at)
    ).all()
    
    return {
        "trends": [
            {
                "date": trend.date.isoformat(),
                "posts_count": trend.posts_count,
                "avg_impressions": round(float(trend.avg_impressions or 0)),
                "avg_engagement_rate": round(float(trend.avg_engagement_rate or 0), 2),
                "total_reactions": int(trend.total_reactions or 0),
                "total_comments": int(trend.total_comments or 0),
                "total_shares": int(trend.total_shares or 0)
            }
            for trend in daily_performance
        ]
    }


@router.get("/best-performing-posts")
async def get_best_performing_posts(
    limit: int = Query(10, ge=1, le=50),
    metric: str = Query("engagement_rate", regex="^(impressions|engagement_rate|reactions|comments|shares)$"),
    days: int = Query(30, ge=7, le=90),
    db: Session = Depends(get_db)
):
    """Get best performing posts by specified metric"""
    cutoff_date = datetime.utcnow() - timedelta(days=days)
    
    # Build query based on metric
    metric_column = getattr(PerformanceMetrics, metric)
    
    best_posts = db.query(
        PostedHistory,
        AIAnalysis,
        RawContent,
        func.max(metric_column).label('best_metric_value'),
        func.max(PerformanceMetrics.impressions).label('final_impressions'),
        func.max(PerformanceMetrics.engagement_rate).label('final_engagement_rate')
    ).join(
        SelectedPost, PostedHistory.selected_post_id == SelectedPost.id
    ).join(
        AIAnalysis, SelectedPost.analysis_id == AIAnalysis.id
    ).join(
        RawContent, AIAnalysis.content_id == RawContent.id
    ).join(
        PerformanceMetrics, PostedHistory.id == PerformanceMetrics.posted_history_id
    ).filter(
        PostedHistory.posted_at >= cutoff_date
    ).group_by(
        PostedHistory.id, AIAnalysis.id, RawContent.id
    ).order_by(
        desc('best_metric_value')
    ).limit(limit).all()
    
    return {
        "metric": metric,
        "posts": [
            {
                "post_id": str(post.PostedHistory.id),
                "linkedin_post_id": post.PostedHistory.linkedin_post_id,
                "title": post.RawContent.title,
                "source": post.RawContent.source,
                "posted_at": post.PostedHistory.posted_at.isoformat() if post.PostedHistory.posted_at else None,
                "hook_variation": post.PostedHistory.hook_variation,
                "final_impressions": int(post.final_impressions or 0),
                "final_engagement_rate": round(float(post.final_engagement_rate or 0), 2),
                "metric_value": float(post.best_metric_value or 0),
                "ai_scores": {
                    "viral_potential": post.AIAnalysis.viral_potential,
                    "engagement_trigger": post.AIAnalysis.engagement_trigger,
                    "dm_trigger": post.AIAnalysis.dm_trigger,
                    "final_score": float(post.AIAnalysis.final_score)
                }
            }
            for post in best_posts
        ]
    }


@router.get("/content-source-performance")
async def get_content_source_performance(
    days: int = Query(30, ge=7, le=90),
    db: Session = Depends(get_db)
):
    """Get performance breakdown by content source"""
    cutoff_date = datetime.utcnow() - timedelta(days=days)
    
    source_performance = db.query(
        RawContent.source,
        func.count(PostedHistory.id).label('posts_count'),
        func.avg(PerformanceMetrics.impressions).label('avg_impressions'),
        func.avg(PerformanceMetrics.engagement_rate).label('avg_engagement_rate'),
        func.sum(PerformanceMetrics.reactions).label('total_reactions'),
        func.sum(PerformanceMetrics.comments).label('total_comments'),
        func.sum(PerformanceMetrics.shares).label('total_shares')
    ).join(
        AIAnalysis, RawContent.id == AIAnalysis.content_id
    ).join(
        SelectedPost, AIAnalysis.id == SelectedPost.analysis_id
    ).join(
        PostedHistory, SelectedPost.id == PostedHistory.selected_post_id
    ).join(
        PerformanceMetrics, PostedHistory.id == PerformanceMetrics.posted_history_id
    ).filter(
        PostedHistory.posted_at >= cutoff_date
    ).group_by(
        RawContent.source
    ).order_by(
        desc('avg_engagement_rate')
    ).all()
    
    return {
        "source_performance": [
            {
                "source": perf.source,
                "posts_count": perf.posts_count,
                "avg_impressions": round(float(perf.avg_impressions or 0)),
                "avg_engagement_rate": round(float(perf.avg_engagement_rate or 0), 2),
                "total_reactions": int(perf.total_reactions or 0),
                "total_comments": int(perf.total_comments or 0),
                "total_shares": int(perf.total_shares or 0)
            }
            for perf in source_performance
        ]
    }


@router.get("/hook-performance")
async def get_hook_performance(
    days: int = Query(30, ge=7, le=90),
    db: Session = Depends(get_db)
):
    """Get performance breakdown by hook variation"""
    cutoff_date = datetime.utcnow() - timedelta(days=days)
    
    hook_performance = db.query(
        PostedHistory.hook_variation,
        func.count(PostedHistory.id).label('posts_count'),
        func.avg(PerformanceMetrics.impressions).label('avg_impressions'),
        func.avg(PerformanceMetrics.engagement_rate).label('avg_engagement_rate'),
        func.sum(PerformanceMetrics.reactions).label('total_reactions'),
        func.sum(PerformanceMetrics.comments).label('total_comments'),
        func.sum(PerformanceMetrics.shares).label('total_shares')
    ).join(
        PerformanceMetrics, PostedHistory.id == PerformanceMetrics.posted_history_id
    ).filter(
        PostedHistory.posted_at >= cutoff_date
    ).group_by(
        PostedHistory.hook_variation
    ).order_by(
        desc('avg_engagement_rate')
    ).all()
    
    return {
        "hook_performance": [
            {
                "hook_variation": perf.hook_variation or 0,
                "posts_count": perf.posts_count,
                "avg_impressions": round(float(perf.avg_impressions or 0)),
                "avg_engagement_rate": round(float(perf.avg_engagement_rate or 0), 2),
                "total_reactions": int(perf.total_reactions or 0),
                "total_comments": int(perf.total_comments or 0),
                "total_shares": int(perf.total_shares or 0)
            }
            for perf in hook_performance
        ]
    }


@router.get("/learning-insights")
async def get_learning_insights(
    active_only: bool = Query(True),
    limit: int = Query(20, ge=1, le=50),
    db: Session = Depends(get_db)
):
    """Get AI learning insights"""
    query = db.query(LearningInsight)
    
    if active_only:
        query = query.filter(LearningInsight.active == True)
    
    insights = query.order_by(desc(LearningInsight.created_at)).limit(limit).all()
    
    return {
        "insights": [
            {
                "id": str(insight.id),
                "insight_type": insight.insight_type,
                "description": insight.insight_description,
                "confidence_score": insight.confidence_score,
                "based_on_posts": insight.based_on_posts,
                "weight_adjustment": float(insight.weight_adjustment or 0),
                "active": insight.active,
                "created_at": insight.created_at.isoformat()
            }
            for insight in insights
        ]
    }


@router.get("/posting-time-analysis")
async def get_posting_time_analysis(
    days: int = Query(30, ge=7, le=90),
    db: Session = Depends(get_db)
):
    """Get optimal posting time analysis"""
    cutoff_date = datetime.utcnow() - timedelta(days=days)
    
    time_performance = db.query(
        func.extract('hour', PostedHistory.posted_at).label('hour'),
        func.count(PostedHistory.id).label('posts_count'),
        func.avg(PerformanceMetrics.impressions).label('avg_impressions'),
        func.avg(PerformanceMetrics.engagement_rate).label('avg_engagement_rate')
    ).join(
        PerformanceMetrics, PostedHistory.id == PerformanceMetrics.posted_history_id
    ).filter(
        PostedHistory.posted_at >= cutoff_date
    ).group_by(
        func.extract('hour', PostedHistory.posted_at)
    ).order_by(
        'hour'
    ).all()
    
    return {
        "time_analysis": [
            {
                "hour": int(time.hour),
                "posts_count": time.posts_count,
                "avg_impressions": round(float(time.avg_impressions or 0)),
                "avg_engagement_rate": round(float(time.avg_engagement_rate or 0), 2)
            }
            for time in time_performance
        ]
    }


@router.get("/prediction-accuracy")
async def get_prediction_accuracy(
    days: int = Query(30, ge=7, le=90),
    db: Session = Depends(get_db)
):
    """Get AI prediction accuracy analysis"""
    cutoff_date = datetime.utcnow() - timedelta(days=days)
    
    # Get posts with predictions and actual performance
    posts_with_predictions = db.query(
        PostedHistory,
        AIAnalysis,
        PerformanceMetrics
    ).join(
        SelectedPost, PostedHistory.selected_post_id == SelectedPost.id
    ).join(
        AIAnalysis, SelectedPost.analysis_id == AIAnalysis.id
    ).join(
        PerformanceMetrics, PostedHistory.id == PerformanceMetrics.posted_history_id
    ).filter(
        and_(
            PostedHistory.posted_at >= cutoff_date,
            PostedHistory.predicted_performance.isnot(None)
        )
    ).all()
    
    if not posts_with_predictions:
        return {"accuracy": "insufficient_data", "posts_analyzed": 0}
    
    accuracy_data = []
    
    for post, analysis, metrics in posts_with_predictions:
        predicted = post.predicted_performance
        
        accuracy_data.append({
            "predicted_viral_potential": predicted.get('viral_potential', 5),
            "actual_impressions": metrics.impressions,
            "predicted_engagement": predicted.get('engagement_trigger', 5),
            "actual_engagement_rate": float(metrics.engagement_rate or 0),
            "predicted_dm_trigger": predicted.get('dm_trigger', 5),
            "ai_final_score": float(analysis.final_score)
        })
    
    return {
        "posts_analyzed": len(accuracy_data),
        "accuracy_data": accuracy_data,
        "summary": {
            "avg_predicted_viral": sum(d['predicted_viral_potential'] for d in accuracy_data) / len(accuracy_data),
            "avg_actual_impressions": sum(d['actual_impressions'] for d in accuracy_data) / len(accuracy_data),
            "avg_predicted_engagement": sum(d['predicted_engagement'] for d in accuracy_data) / len(accuracy_data),
            "avg_actual_engagement": sum(d['actual_engagement_rate'] for d in accuracy_data) / len(accuracy_data)
        }
    }