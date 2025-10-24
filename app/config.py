from pydantic_settings import BaseSettings
from typing import Optional
import os


class Settings(BaseSettings):
    # Database
    database_url: str = "postgresql://postgres:postgres@localhost:5432/linkedin_automation"
    
    # Redis
    redis_url: str = "redis://localhost:6379/0"
    
    # Celery
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/0"
    
    # API Keys
    google_gemini_api_key: str = ""
    linkedin_client_id: str = ""
    linkedin_client_secret: str = ""
    linkedin_access_token: str = ""
    linkedin_user_id: str = ""
    reddit_client_id: str = ""
    reddit_client_secret: str = ""
    reddit_user_agent: str = "LinkedInAutomation/1.0"
    twitter_bearer_token: str = ""
    newsapi_key: str = ""
    
    # Security
    secret_key: str = "your-secret-key-change-this-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    
    # Logging
    log_level: str = "INFO"
    sentry_dsn: Optional[str] = None
    
    # Rate Limiting
    max_posts_per_day: int = 1
    max_comment_replies_per_day: int = 20
    max_connection_requests_per_day: int = 5
    
    # Content Settings
    min_content_score: float = 7.0
    quality_gate_threshold: float = 6.0
    content_cache_hours: int = 6
    
    # Posting Schedule
    content_selection_hour: int = 10  # 10:00 AM
    posting_hour: int = 11  # 11:00 AM
    learning_algorithm_hour: int = 23  # 11:00 PM
    
    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()