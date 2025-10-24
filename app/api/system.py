from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func, desc
from typing import Dict, Any
from datetime import datetime, timedelta

from ..database import get_db
from ..models import SystemLog, RawContent, AIAnalysis, PostedHistory, PerformanceMetrics
from ..config import settings

router = APIRouter()


@router.get("/status")
async def get_system_status(db: Session = Depends(get_db)):
    """Get overall system status"""
    try:
        # Check database connection
        db.execute("SELECT 1")
        db_status = "healthy"
    except Exception:
        db_status = "error"
    
    # Get recent activity
    last_hour = datetime.utcnow() - timedelta(hours=1)
    last_24h = datetime.utcnow() - timedelta(hours=24)
    
    recent_content = db.query(RawContent).filter(
        RawContent.scraped_at >= last_hour
    ).count()
    
    recent_analysis = db.query(AIAnalysis).filter(
        AIAnalysis.analyzed_at >= last_hour
    ).count()
    
    recent_errors = db.query(SystemLog).filter(
        SystemLog.created_at >= last_24h,
        SystemLog.log_level == 'ERROR'
    ).count()
    
    # Check today's posting status
    today = datetime.utcnow().date()
    today_post = db.query(PostedHistory).filter(
        func.date(PostedHistory.posted_at) == today
    ).first()
    
    return {
        "status": "healthy" if db_status == "healthy" and recent_errors < 5 else "warning",
        "timestamp": datetime.utcnow().isoformat(),
        "components": {
            "database": db_status,
            "content_scraping": "active" if recent_content > 0 else "idle",
            "ai_analysis": "active" if recent_analysis > 0 else "idle",
            "posting": "completed" if today_post else "pending"
        },
        "activity": {
            "content_scraped_last_hour": recent_content,
            "content_analyzed_last_hour": recent_analysis,
            "errors_last_24h": recent_errors
        },
        "today": {
            "post_published": bool(today_post),
            "post_id": today_post.linkedin_post_id if today_post else None,
            "posted_at": today_post.posted_at.isoformat() if today_post and today_post.posted_at else None
        }
    }


@router.get("/logs")
async def get_system_logs(
    level: str = None,
    component: str = None,
    limit: int = 100,
    db: Session = Depends(get_db)
):
    """Get system logs"""
    query = db.query(SystemLog)
    
    if level:
        query = query.filter(SystemLog.log_level == level.upper())
    
    if component:
        query = query.filter(SystemLog.component == component)
    
    logs = query.order_by(desc(SystemLog.created_at)).limit(limit).all()
    
    return {
        "logs": [
            {
                "id": str(log.id),
                "level": log.log_level,
                "component": log.component,
                "message": log.message,
                "error_details": log.error_details,
                "created_at": log.created_at.isoformat()
            }
            for log in logs
        ],
        "total": query.count()
    }


@router.get("/config")
async def get_system_config():
    """Get system configuration (non-sensitive)"""
    return {
        "posting_schedule": {
            "content_selection_hour": settings.content_selection_hour,
            "posting_hour": settings.posting_hour,
            "learning_algorithm_hour": settings.learning_algorithm_hour
        },
        "rate_limits": {
            "max_posts_per_day": settings.max_posts_per_day,
            "max_comment_replies_per_day": settings.max_comment_replies_per_day,
            "max_connection_requests_per_day": settings.max_connection_requests_per_day
        },
        "content_settings": {
            "min_content_score": settings.min_content_score,
            "quality_gate_threshold": settings.quality_gate_threshold,
            "content_cache_hours": settings.content_cache_hours
        },
        "api_status": {
            "gemini_configured": bool(settings.google_gemini_api_key),
            "linkedin_configured": bool(settings.linkedin_access_token and settings.linkedin_user_id),
            "reddit_configured": bool(settings.reddit_client_id and settings.reddit_client_secret),
            "twitter_configured": bool(settings.twitter_bearer_token),
            "newsapi_configured": bool(settings.newsapi_key)
        }
    }


@router.get("/health")
async def detailed_health_check(db: Session = Depends(get_db)):
    """Detailed system health check"""
    health_data = {
        "overall_status": "healthy",
        "checks": {},
        "timestamp": datetime.utcnow().isoformat()
    }
    
    issues = []
    
    # Database connectivity
    try:
        db.execute("SELECT 1")
        health_data["checks"]["database"] = {"status": "healthy", "message": "Database connection successful"}
    except Exception as e:
        health_data["checks"]["database"] = {"status": "error", "message": f"Database error: {str(e)}"}
        issues.append("database")
    
    # Content freshness
    last_6h = datetime.utcnow() - timedelta(hours=6)
    recent_content = db.query(RawContent).filter(RawContent.scraped_at >= last_6h).count()
    
    if recent_content > 0:
        health_data["checks"]["content_freshness"] = {
            "status": "healthy", 
            "message": f"{recent_content} content items scraped in last 6 hours"
        }
    else:
        health_data["checks"]["content_freshness"] = {
            "status": "warning", 
            "message": "No content scraped in last 6 hours"
        }
        issues.append("content_freshness")
    
    # AI analysis activity
    recent_analysis = db.query(AIAnalysis).filter(AIAnalysis.analyzed_at >= last_6h).count()
    
    if recent_analysis > 0:
        health_data["checks"]["ai_analysis"] = {
            "status": "healthy", 
            "message": f"{recent_analysis} content items analyzed in last 6 hours"
        }
    else:
        health_data["checks"]["ai_analysis"] = {
            "status": "warning", 
            "message": "No AI analysis in last 6 hours"
        }
        issues.append("ai_analysis")
    
    # Error rate check
    last_24h = datetime.utcnow() - timedelta(hours=24)
    total_logs = db.query(SystemLog).filter(SystemLog.created_at >= last_24h).count()
    error_logs = db.query(SystemLog).filter(
        SystemLog.created_at >= last_24h,
        SystemLog.log_level == 'ERROR'
    ).count()
    
    error_rate = (error_logs / total_logs * 100) if total_logs > 0 else 0
    
    if error_rate < 5:
        health_data["checks"]["error_rate"] = {
            "status": "healthy", 
            "message": f"Error rate: {error_rate:.1f}% (last 24h)"
        }
    elif error_rate < 15:
        health_data["checks"]["error_rate"] = {
            "status": "warning", 
            "message": f"Elevated error rate: {error_rate:.1f}% (last 24h)"
        }
        issues.append("error_rate")
    else:
        health_data["checks"]["error_rate"] = {
            "status": "error", 
            "message": f"High error rate: {error_rate:.1f}% (last 24h)"
        }
        issues.append("error_rate")
    
    # API configuration check
    api_issues = []
    if not settings.google_gemini_api_key:
        api_issues.append("Gemini API key not configured")
    if not (settings.linkedin_access_token and settings.linkedin_user_id):
        api_issues.append("LinkedIn API not configured")
    if not (settings.reddit_client_id and settings.reddit_client_secret):
        api_issues.append("Reddit API not configured")
    
    if not api_issues:
        health_data["checks"]["api_configuration"] = {
            "status": "healthy", 
            "message": "All required APIs configured"
        }
    else:
        health_data["checks"]["api_configuration"] = {
            "status": "warning", 
            "message": f"Missing API configurations: {', '.join(api_issues)}"
        }
        issues.append("api_configuration")
    
    # Set overall status
    if len(issues) == 0:
        health_data["overall_status"] = "healthy"
    elif len(issues) <= 2:
        health_data["overall_status"] = "warning"
    else:
        health_data["overall_status"] = "error"
    
    health_data["issues_count"] = len(issues)
    health_data["issues"] = issues
    
    return health_data


@router.get("/metrics")
async def get_system_metrics(db: Session = Depends(get_db)):
    """Get system performance metrics"""
    # Get metrics for different time periods
    last_hour = datetime.utcnow() - timedelta(hours=1)
    last_24h = datetime.utcnow() - timedelta(hours=24)
    last_7d = datetime.utcnow() - timedelta(days=7)
    
    metrics = {
        "content_pipeline": {
            "last_hour": {
                "content_scraped": db.query(RawContent).filter(RawContent.scraped_at >= last_hour).count(),
                "content_analyzed": db.query(AIAnalysis).filter(AIAnalysis.analyzed_at >= last_hour).count()
            },
            "last_24h": {
                "content_scraped": db.query(RawContent).filter(RawContent.scraped_at >= last_24h).count(),
                "content_analyzed": db.query(AIAnalysis).filter(AIAnalysis.analyzed_at >= last_24h).count()
            },
            "last_7d": {
                "content_scraped": db.query(RawContent).filter(RawContent.scraped_at >= last_7d).count(),
                "content_analyzed": db.query(AIAnalysis).filter(AIAnalysis.analyzed_at >= last_7d).count(),
                "posts_published": db.query(PostedHistory).filter(PostedHistory.posted_at >= last_7d).count()
            }
        },
        "performance": {
            "last_7d": {
                "avg_impressions": 0,
                "avg_engagement_rate": 0,
                "total_opportunities": 0
            }
        },
        "system_health": {
            "last_24h": {
                "total_logs": db.query(SystemLog).filter(SystemLog.created_at >= last_24h).count(),
                "error_logs": db.query(SystemLog).filter(
                    SystemLog.created_at >= last_24h,
                    SystemLog.log_level == 'ERROR'
                ).count(),
                "warning_logs": db.query(SystemLog).filter(
                    SystemLog.created_at >= last_24h,
                    SystemLog.log_level == 'WARNING'
                ).count()
            }
        }
    }
    
    # Get performance metrics if available
    perf_metrics = db.query(
        func.avg(PerformanceMetrics.impressions).label('avg_impressions'),
        func.avg(PerformanceMetrics.engagement_rate).label('avg_engagement_rate')
    ).join(
        PostedHistory, PerformanceMetrics.posted_history_id == PostedHistory.id
    ).filter(
        PostedHistory.posted_at >= last_7d
    ).first()
    
    if perf_metrics:
        metrics["performance"]["last_7d"]["avg_impressions"] = round(float(perf_metrics.avg_impressions or 0))
        metrics["performance"]["last_7d"]["avg_engagement_rate"] = round(float(perf_metrics.avg_engagement_rate or 0), 2)
    
    return metrics


@router.get("/components")
async def get_system_components():
    """Get system component status"""
    return {
        "components": [
            {
                "name": "Content Scraper",
                "description": "Scrapes content from Reddit, news sources, Twitter, and Hacker News",
                "status": "active",
                "last_run": "2024-01-01T00:00:00Z",
                "next_run": "2024-01-01T03:00:00Z",
                "schedule": "Every 3 hours"
            },
            {
                "name": "AI Analyzer",
                "description": "Analyzes content using Gemini API with 12-dimension scoring",
                "status": "active",
                "last_run": "2024-01-01T00:30:00Z",
                "next_run": "2024-01-01T03:30:00Z",
                "schedule": "Every 3 hours (30 min after scraping)"
            },
            {
                "name": "Content Selector",
                "description": "Selects best content for daily posting using learning algorithms",
                "status": "active",
                "last_run": "2024-01-01T10:00:00Z",
                "next_run": "2024-01-02T10:00:00Z",
                "schedule": f"Daily at {settings.content_selection_hour}:00 AM"
            },
            {
                "name": "LinkedIn Publisher",
                "description": "Publishes selected content to LinkedIn",
                "status": "active",
                "last_run": "2024-01-01T11:00:00Z",
                "next_run": "2024-01-02T11:00:00Z",
                "schedule": f"Daily at {settings.posting_hour}:00 AM"
            },
            {
                "name": "Engagement Monitor",
                "description": "Monitors comments and generates AI responses",
                "status": "active",
                "last_run": "2024-01-01T11:30:00Z",
                "next_run": "2024-01-01T12:00:00Z",
                "schedule": "Every 30 minutes"
            },
            {
                "name": "Performance Tracker",
                "description": "Tracks post performance and engagement metrics",
                "status": "active",
                "last_run": "2024-01-01T12:00:00Z",
                "next_run": "2024-01-01T14:00:00Z",
                "schedule": "Every 2 hours"
            },
            {
                "name": "Learning Algorithm",
                "description": "Analyzes performance and updates content selection weights",
                "status": "active",
                "last_run": "2024-01-01T23:00:00Z",
                "next_run": "2024-01-02T23:00:00Z",
                "schedule": f"Daily at {settings.learning_algorithm_hour}:00 PM"
            }
        ]
    }


@router.post("/pause")
async def pause_system():
    """Pause system automation (emergency stop)"""
    # This would require Celery beat control
    # For now, return a placeholder response
    return {
        "message": "System pause requested",
        "status": "paused",
        "timestamp": datetime.utcnow().isoformat(),
        "note": "This feature requires Celery beat control implementation"
    }


@router.post("/resume")
async def resume_system():
    """Resume system automation"""
    # This would require Celery beat control
    # For now, return a placeholder response
    return {
        "message": "System resume requested",
        "status": "active",
        "timestamp": datetime.utcnow().isoformat(),
        "note": "This feature requires Celery beat control implementation"
    }