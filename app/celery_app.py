# celery app 
from celery import Celery
from celery.schedules import crontab
from .config import settings

# Create Celery app
celery_app = Celery(
    "linkedin_automation",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=[
        "app.tasks.content_scraper",
        "app.tasks.ai_analyzer",
        "app.tasks.content_selector",
        "app.tasks.linkedin_publisher",
        "app.tasks.engagement_monitor",
        "app.tasks.performance_tracker",
        "app.tasks.learning_algorithm"
    ]
)

# Celery configuration
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=30 * 60,  # 30 minutes
    task_soft_time_limit=25 * 60,  # 25 minutes
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=1000,
)

# Schedule configuration
celery_app.conf.beat_schedule = {
    # Content scraping every 3 hours
    "scrape-reddit-content": {
        "task": "app.tasks.content_scraper.scrape_reddit_content",
        "schedule": crontab(minute=0, hour="*/3"),
    },
    "scrape-news-content": {
        "task": "app.tasks.content_scraper.scrape_news_content",
        "schedule": crontab(minute=15, hour="*/3"),
    },
    "scrape-twitter-content": {
        "task": "app.tasks.content_scraper.scrape_twitter_content",
        "schedule": crontab(minute=30, hour="*/3"),
    },
    "scrape-hackernews-content": {
        "task": "app.tasks.content_scraper.scrape_hackernews_content",
        "schedule": crontab(minute=45, hour="*/3"),
    },
    
    # AI analysis every 3 hours (after scraping)
    "analyze-new-content": {
        "task": "app.tasks.ai_analyzer.analyze_new_content",
        "schedule": crontab(minute=30, hour="*/3"),
    },
    
    # Daily content selection at 10:00 AM
    "select-daily-post": {
        "task": "app.tasks.content_selector.select_daily_post",
        "schedule": crontab(minute=0, hour=settings.content_selection_hour),
    },
    
    # Daily posting at 11:00 AM
    "publish-selected-post": {
        "task": "app.tasks.linkedin_publisher.publish_selected_post",
        "schedule": crontab(minute=0, hour=settings.posting_hour),
    },
    
    # Comment monitoring every 30 minutes (for recent posts)
    "monitor-comments": {
        "task": "app.tasks.engagement_monitor.monitor_comments",
        "schedule": crontab(minute="*/30"),
    },
    
    # Performance tracking every 2 hours
    "track-performance": {
        "task": "app.tasks.performance_tracker.track_performance",
        "schedule": crontab(minute=0, hour="*/2"),
    },
    
    # Learning algorithm execution daily at 11:00 PM
    "run-learning-algorithm": {
        "task": "app.tasks.learning_algorithm.run_learning_algorithm",
        "schedule": crontab(minute=0, hour=settings.learning_algorithm_hour),
    },
    
    # Cleanup old data weekly
    "cleanup-old-data": {
        "task": "app.tasks.maintenance.cleanup_old_data",
        "schedule": crontab(minute=0, hour=2, day_of_week=0),  # Sunday 2 AM
    },
}

celery_app.conf.timezone = "UTC"