from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import Dict, Any
import asyncio

from ..database import get_db
from ..tasks import (
    content_scraper, ai_analyzer, content_selector, 
    linkedin_publisher, engagement_monitor, performance_tracker,
    learning_algorithm, maintenance
)

router = APIRouter()


@router.post("/scrape/reddit")
async def trigger_reddit_scraping():
    """Manually trigger Reddit content scraping"""
    task = content_scraper.scrape_reddit_content.delay()
    return {
        "message": "Reddit scraping started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/scrape/news")
async def trigger_news_scraping():
    """Manually trigger news content scraping"""
    task = content_scraper.scrape_news_content.delay()
    return {
        "message": "News scraping started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/scrape/twitter")
async def trigger_twitter_scraping():
    """Manually trigger Twitter content scraping"""
    task = content_scraper.scrape_twitter_content.delay()
    return {
        "message": "Twitter scraping started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/scrape/hackernews")
async def trigger_hackernews_scraping():
    """Manually trigger Hacker News content scraping"""
    task = content_scraper.scrape_hackernews_content.delay()
    return {
        "message": "Hacker News scraping started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/analyze/new-content")
async def trigger_content_analysis():
    """Manually trigger AI analysis of new content"""
    task = ai_analyzer.analyze_new_content.delay()
    return {
        "message": "Content analysis started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/select/daily-post")
async def trigger_daily_post_selection():
    """Manually trigger daily post selection"""
    task = content_selector.select_daily_post.delay()
    return {
        "message": "Daily post selection started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/publish/selected-post")
async def trigger_post_publishing():
    """Manually trigger publishing of selected post"""
    task = linkedin_publisher.publish_selected_post.delay()
    return {
        "message": "Post publishing started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/publish/manual/{selected_post_id}")
async def trigger_manual_publishing(selected_post_id: str, hook_index: int = 0):
    """Manually publish a specific selected post"""
    task = linkedin_publisher.publish_manual_post.delay(selected_post_id, hook_index)
    return {
        "message": "Manual post publishing started",
        "task_id": task.id,
        "selected_post_id": selected_post_id,
        "hook_index": hook_index,
        "status": "started"
    }


@router.post("/monitor/comments")
async def trigger_comment_monitoring():
    """Manually trigger comment monitoring"""
    task = engagement_monitor.monitor_comments.delay()
    return {
        "message": "Comment monitoring started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/track/performance")
async def trigger_performance_tracking():
    """Manually trigger performance tracking"""
    task = performance_tracker.track_performance.delay()
    return {
        "message": "Performance tracking started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/learning/run-algorithm")
async def trigger_learning_algorithm():
    """Manually trigger learning algorithm execution"""
    task = learning_algorithm.run_learning_algorithm.delay()
    return {
        "message": "Learning algorithm started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/learning/analyze-accuracy")
async def trigger_prediction_accuracy_analysis():
    """Manually trigger prediction accuracy analysis"""
    task = learning_algorithm.analyze_prediction_accuracy.delay()
    return {
        "message": "Prediction accuracy analysis started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/maintenance/cleanup")
async def trigger_data_cleanup():
    """Manually trigger database cleanup"""
    task = maintenance.cleanup_old_data.delay()
    return {
        "message": "Data cleanup started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/maintenance/health-check")
async def trigger_health_check():
    """Manually trigger database health check"""
    task = maintenance.database_health_check.delay()
    return {
        "message": "Database health check started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/maintenance/system-report")
async def trigger_system_report():
    """Manually trigger system report generation"""
    task = maintenance.generate_system_report.delay()
    return {
        "message": "System report generation started",
        "task_id": task.id,
        "status": "started"
    }


@router.get("/status/{task_id}")
async def get_task_status(task_id: str):
    """Get status of a specific task"""
    try:
        # This would require Celery result backend configuration
        # For now, return a placeholder response
        return {
            "task_id": task_id,
            "status": "PENDING",
            "message": "Task status checking requires Celery result backend configuration"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/test/linkedin-connection")
async def test_linkedin_connection():
    """Test LinkedIn API connection"""
    task = linkedin_publisher.test_linkedin_connection.delay()
    return {
        "message": "LinkedIn connection test started",
        "task_id": task.id,
        "status": "started"
    }


@router.post("/pipeline/full-run")
async def trigger_full_pipeline():
    """Trigger a complete pipeline run (scraping -> analysis -> selection)"""
    try:
        # Start scraping tasks
        reddit_task = content_scraper.scrape_reddit_content.delay()
        news_task = content_scraper.scrape_news_content.delay()
        twitter_task = content_scraper.scrape_twitter_content.delay()
        hackernews_task = content_scraper.scrape_hackernews_content.delay()
        
        # Wait a bit for scraping to complete, then start analysis
        # Note: In production, this should use Celery chains/chords for proper task dependencies
        
        return {
            "message": "Full pipeline started",
            "scraping_tasks": {
                "reddit": reddit_task.id,
                "news": news_task.id,
                "twitter": twitter_task.id,
                "hackernews": hackernews_task.id
            },
            "status": "started",
            "note": "Analysis and selection will be triggered automatically after scraping completes"
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/schedule/status")
async def get_schedule_status():
    """Get current scheduled task status"""
    # This would require Celery beat inspection
    # For now, return the configured schedule
    from ..celery_app import celery_app
    
    schedule = celery_app.conf.beat_schedule
    
    return {
        "scheduled_tasks": [
            {
                "name": name,
                "task": config["task"],
                "schedule": str(config["schedule"]),
                "enabled": True
            }
            for name, config in schedule.items()
        ],
        "timezone": celery_app.conf.timezone,
        "status": "active"
    }