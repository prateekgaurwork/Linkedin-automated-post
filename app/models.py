# models file 
from sqlalchemy import Column, String, Integer, Text, DateTime, Boolean, DECIMAL, ForeignKey, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid

Base = declarative_base()


class RawContent(Base):
    __tablename__ = "raw_content"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source = Column(String(50), nullable=False)
    title = Column(Text, nullable=False)
    content = Column(Text)
    url = Column(Text, unique=True)
    author = Column(String(255))
    published_at = Column(DateTime)
    scraped_at = Column(DateTime, default=func.now())
    engagement_score = Column(Integer)
    comments_count = Column(Integer)
    shares_count = Column(Integer)
    raw_data = Column(JSON)
    
    # Relationships
    ai_analysis = relationship("AIAnalysis", back_populates="content", uselist=False)
    selected_posts = relationship("SelectedPost", back_populates="content")


class AIAnalysis(Base):
    __tablename__ = "ai_analysis"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    content_id = Column(UUID(as_uuid=True), ForeignKey("raw_content.id"), nullable=False)
    viral_potential = Column(Integer)
    engagement_trigger = Column(Integer)
    controversy_level = Column(Integer)
    actionability = Column(Integer)
    emotional_impact = Column(Integer)
    career_relevance = Column(Integer)
    timeliness = Column(Integer)
    credibility = Column(Integer)
    uniqueness = Column(Integer)
    shareability = Column(Integer)
    comment_worthiness = Column(Integer)
    dm_trigger = Column(Integer)
    final_score = Column(DECIMAL(5, 2))
    viral_hooks = Column(JSON)
    linkedin_post_draft = Column(Text)
    engagement_question = Column(Text)
    target_audience = Column(Text)
    best_posting_time = Column(String(20))
    passed_quality_gate = Column(Boolean, default=False)
    analyzed_at = Column(DateTime, default=func.now())
    
    # Relationships
    content = relationship("RawContent", back_populates="ai_analysis")
    selected_posts = relationship("SelectedPost", back_populates="analysis")


class SelectedPost(Base):
    __tablename__ = "selected_posts"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    content_id = Column(UUID(as_uuid=True), ForeignKey("raw_content.id"), nullable=False)
    analysis_id = Column(UUID(as_uuid=True), ForeignKey("ai_analysis.id"), nullable=False)
    selection_date = Column(DateTime)
    selection_score = Column(DECIMAL(5, 2))
    selection_reason = Column(Text)
    hook_used = Column(Integer)
    scheduled_time = Column(DateTime)
    backup_posts = Column(JSON)
    selected_at = Column(DateTime, default=func.now())
    
    # Relationships
    content = relationship("RawContent", back_populates="selected_posts")
    analysis = relationship("AIAnalysis", back_populates="selected_posts")
    posted_history = relationship("PostedHistory", back_populates="selected_post", uselist=False)


class PostedHistory(Base):
    __tablename__ = "posted_history"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    selected_post_id = Column(UUID(as_uuid=True), ForeignKey("selected_posts.id"), nullable=False)
    linkedin_post_id = Column(String(255))
    posted_at = Column(DateTime)
    post_text = Column(Text)
    hook_variation = Column(Integer)
    predicted_performance = Column(JSON)
    source_url = Column(Text)
    
    # Relationships
    selected_post = relationship("SelectedPost", back_populates="posted_history")
    performance_metrics = relationship("PerformanceMetrics", back_populates="posted_history")
    opportunities = relationship("Opportunity", back_populates="posted_history")


class PerformanceMetrics(Base):
    __tablename__ = "performance_metrics"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    posted_history_id = Column(UUID(as_uuid=True), ForeignKey("posted_history.id"), nullable=False)
    checked_at = Column(DateTime)
    hours_since_post = Column(Integer)
    impressions = Column(Integer)
    reactions = Column(Integer)
    comments = Column(Integer)
    shares = Column(Integer)
    engagement_rate = Column(DECIMAL(5, 2))
    profile_views_spike = Column(Integer)
    connection_requests = Column(Integer)
    
    # Relationships
    posted_history = relationship("PostedHistory", back_populates="performance_metrics")


class LearningInsight(Base):
    __tablename__ = "learning_insights"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    insight_type = Column(String(50))
    insight_description = Column(Text)
    confidence_score = Column(Integer)
    based_on_posts = Column(Integer)
    weight_adjustment = Column(DECIMAL(3, 2))
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=func.now())


class Opportunity(Base):
    __tablename__ = "opportunities"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    posted_history_id = Column(UUID(as_uuid=True), ForeignKey("posted_history.id"), nullable=False)
    commenter_name = Column(String(255))
    comment_text = Column(Text)
    opportunity_type = Column(String(50))
    confidence_score = Column(Integer)
    flagged_at = Column(DateTime, default=func.now())
    status = Column(String(20), default='new')
    
    # Relationships
    posted_history = relationship("PostedHistory", back_populates="opportunities")


class SystemLog(Base):
    __tablename__ = "system_logs"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    log_level = Column(String(10))
    component = Column(String(50))
    message = Column(Text)
    error_details = Column(JSON)
    created_at = Column(DateTime, default=func.now())