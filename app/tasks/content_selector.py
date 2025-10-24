import logging
from datetime import datetime, timedelta, date
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import and_, desc, func

from ..celery_app import celery_app
from ..database import SessionLocal
from ..models import (
    RawContent, AIAnalysis, SelectedPost, PostedHistory, 
    PerformanceMetrics, LearningInsight, SystemLog
)
from ..config import settings

logger = logging.getLogger(__name__)


def log_system_event(db: Session, level: str, component: str, message: str, error_details: Dict = None):
    """Log system events to database"""
    log_entry = SystemLog(
        log_level=level,
        component=component,
        message=message,
        error_details=error_details
    )
    db.add(log_entry)
    db.commit()


def get_historical_performance_patterns(db: Session) -> Dict[str, Any]:
    """Analyze historical performance to inform selection"""
    # Get performance data from last 30 days
    cutoff_date = datetime.utcnow() - timedelta(days=30)
    
    # Query for performance patterns
    performance_query = db.query(
        PostedHistory,
        AIAnalysis,
        func.avg(PerformanceMetrics.engagement_rate).label('avg_engagement'),
        func.max(PerformanceMetrics.impressions).label('max_impressions')
    ).join(
        SelectedPost, PostedHistory.selected_post_id == SelectedPost.id
    ).join(
        AIAnalysis, SelectedPost.analysis_id == AIAnalysis.id
    ).join(
        PerformanceMetrics, PostedHistory.id == PerformanceMetrics.posted_history_id
    ).filter(
        PostedHistory.posted_at >= cutoff_date
    ).group_by(
        PostedHistory.id, AIAnalysis.id
    ).all()
    
    patterns = {
        'best_hook_types': {},
        'best_content_types': {},
        'best_posting_times': {},
        'engagement_predictors': {},
        'avg_performance': 0.0
    }
    
    if performance_query:
        total_engagement = 0
        count = 0
        
        for post, analysis, avg_engagement, max_impressions in performance_query:
            if avg_engagement:
                total_engagement += float(avg_engagement)
                count += 1
                
                # Track hook performance
                hook_used = post.hook_variation or 0
                if hook_used not in patterns['best_hook_types']:
                    patterns['best_hook_types'][hook_used] = []
                patterns['best_hook_types'][hook_used].append(float(avg_engagement))
                
                # Track posting time performance
                posting_hour = post.posted_at.hour if post.posted_at else 11
                if posting_hour not in patterns['best_posting_times']:
                    patterns['best_posting_times'][posting_hour] = []
                patterns['best_posting_times'][posting_hour].append(float(avg_engagement))
        
        if count > 0:
            patterns['avg_performance'] = total_engagement / count
    
    return patterns


def get_learning_weights(db: Session) -> Dict[str, float]:
    """Get current learning weights from insights"""
    weights = {
        'viral_potential': 0.20,
        'dm_trigger': 0.20,
        'engagement_trigger': 0.15,
        'career_relevance': 0.15,
        'actionability': 0.10,
        'shareability': 0.10,
        'comment_worthiness': 0.05,
        'emotional_impact': 0.05
    }
    
    # Apply learning adjustments
    active_insights = db.query(LearningInsight).filter(
        LearningInsight.active == True
    ).all()
    
    for insight in active_insights:
        if insight.insight_type in weights and insight.weight_adjustment:
            weights[insight.insight_type] *= (1 + float(insight.weight_adjustment))
    
    return weights


def calculate_selection_score(analysis: AIAnalysis, patterns: Dict[str, Any], weights: Dict[str, float]) -> float:
    """Calculate selection score with learning adjustments"""
    # Base score from AI analysis
    base_score = (
        analysis.viral_potential * weights.get('viral_potential', 0.20) +
        analysis.dm_trigger * weights.get('dm_trigger', 0.20) +
        analysis.engagement_trigger * weights.get('engagement_trigger', 0.15) +
        analysis.career_relevance * weights.get('career_relevance', 0.15) +
        analysis.actionability * weights.get('actionability', 0.10) +
        analysis.shareability * weights.get('shareability', 0.10) +
        analysis.comment_worthiness * weights.get('comment_worthiness', 0.05) +
        analysis.emotional_impact * weights.get('emotional_impact', 0.05)
    )
    
    # Apply bonus multipliers
    bonus = 0.0
    
    # Source reliability bonus
    if analysis.content.source.startswith('reddit_') and analysis.content.engagement_score >= 500:
        bonus += 0.5
    elif analysis.content.source in ['techcrunch_ai', 'mit_tech_review']:
        bonus += 0.3
    
    # Freshness bonus (content published in last 6 hours)
    if analysis.content.published_at:
        hours_old = (datetime.utcnow() - analysis.content.published_at).total_seconds() / 3600
        if hours_old <= 6:
            bonus += 0.6
        elif hours_old <= 24:
            bonus += 0.3
    
    # AI + career keywords bonus
    title_content = (analysis.content.title + " " + (analysis.content.content or "")).lower()
    if any(keyword in title_content for keyword in ['ai', 'artificial intelligence']) and \
       any(keyword in title_content for keyword in ['job', 'career', 'business', 'work']):
        bonus += 0.4
    
    return base_score + bonus


def check_diversity_requirements(db: Session, candidate_analysis: AIAnalysis) -> bool:
    """Check if content meets diversity requirements"""
    # Get last 7 days of posts
    week_ago = datetime.utcnow() - timedelta(days=7)
    
    recent_posts = db.query(PostedHistory).join(
        SelectedPost, PostedHistory.selected_post_id == SelectedPost.id
    ).join(
        AIAnalysis, SelectedPost.analysis_id == AIAnalysis.id
    ).join(
        RawContent, AIAnalysis.content_id == RawContent.id
    ).filter(
        PostedHistory.posted_at >= week_ago
    ).all()
    
    if not recent_posts:
        return True  # No diversity constraints if no recent posts
    
    # Check source diversity
    recent_sources = [post.selected_post.analysis.content.source for post in recent_posts]
    candidate_source = candidate_analysis.content.source
    
    # Don't post from same source 3 days in a row
    if len(recent_sources) >= 3 and all(source == candidate_source for source in recent_sources[-3:]):
        return False
    
    # Check content type diversity (based on controversy level as proxy)
    recent_controversy_levels = [post.selected_post.analysis.controversy_level for post in recent_posts]
    
    # Avoid same controversy level 2 days in a row
    if len(recent_controversy_levels) >= 2 and \
       all(abs(level - candidate_analysis.controversy_level) <= 1 for level in recent_controversy_levels[-2:]):
        return False
    
    return True


def check_duplicate_prevention(db: Session, candidate_analysis: AIAnalysis) -> bool:
    """Check for duplicate content"""
    # Check URL duplicates in last 90 days
    ninety_days_ago = datetime.utcnow() - timedelta(days=90)
    
    existing_url = db.query(PostedHistory).join(
        SelectedPost, PostedHistory.selected_post_id == SelectedPost.id
    ).join(
        AIAnalysis, SelectedPost.analysis_id == AIAnalysis.id
    ).join(
        RawContent, AIAnalysis.content_id == RawContent.id
    ).filter(
        and_(
            RawContent.url == candidate_analysis.content.url,
            PostedHistory.posted_at >= ninety_days_ago
        )
    ).first()
    
    if existing_url:
        return False
    
    # Check title similarity (80%+ similar)
    # Simple word overlap check
    candidate_words = set(candidate_analysis.content.title.lower().split())
    
    recent_posts = db.query(PostedHistory).join(
        SelectedPost, PostedHistory.selected_post_id == SelectedPost.id
    ).join(
        AIAnalysis, SelectedPost.analysis_id == AIAnalysis.id
    ).join(
        RawContent, AIAnalysis.content_id == RawContent.id
    ).filter(
        PostedHistory.posted_at >= ninety_days_ago
    ).all()
    
    for post in recent_posts:
        existing_words = set(post.selected_post.analysis.content.title.lower().split())
        if len(candidate_words & existing_words) / len(candidate_words | existing_words) > 0.8:
            return False
    
    # Check same topic in last 3 days
    three_days_ago = datetime.utcnow() - timedelta(days=3)
    
    # Simple topic detection based on key terms
    candidate_topics = set()
    title_content = (candidate_analysis.content.title + " " + (candidate_analysis.content.content or "")).lower()
    
    topic_keywords = {
        'ai': ['ai', 'artificial intelligence', 'machine learning', 'chatgpt', 'openai'],
        'career': ['job', 'career', 'hiring', 'interview', 'salary'],
        'startup': ['startup', 'entrepreneur', 'funding', 'venture'],
        'tech': ['technology', 'software', 'programming', 'developer']
    }
    
    for topic, keywords in topic_keywords.items():
        if any(keyword in title_content for keyword in keywords):
            candidate_topics.add(topic)
    
    recent_topic_posts = db.query(PostedHistory).join(
        SelectedPost, PostedHistory.selected_post_id == SelectedPost.id
    ).join(
        AIAnalysis, SelectedPost.analysis_id == AIAnalysis.id
    ).join(
        RawContent, AIAnalysis.content_id == RawContent.id
    ).filter(
        PostedHistory.posted_at >= three_days_ago
    ).all()
    
    for post in recent_topic_posts:
        post_content = (post.selected_post.analysis.content.title + " " + 
                       (post.selected_post.analysis.content.content or "")).lower()
        
        post_topics = set()
        for topic, keywords in topic_keywords.items():
            if any(keyword in post_content for keyword in keywords):
                post_topics.add(topic)
        
        # If significant topic overlap, reject
        if len(candidate_topics & post_topics) >= 2:
            return False
    
    return True


@celery_app.task(bind=True)
def select_daily_post(self):
    """Select the best content for today's post"""
    db = SessionLocal()
    
    try:
        today = date.today()
        
        # Check if already selected for today
        existing_selection = db.query(SelectedPost).filter(
            func.date(SelectedPost.selection_date) == today
        ).first()
        
        if existing_selection:
            log_system_event(db, "INFO", "content_selector", 
                            f"Post already selected for {today}")
            db.close()
            return {"status": "already_selected", "post_id": str(existing_selection.id)}
        
        # Get candidate pool (analyzed content that passed quality gate)
        candidates = db.query(AIAnalysis).join(
            RawContent, AIAnalysis.content_id == RawContent.id
        ).filter(
            and_(
                AIAnalysis.passed_quality_gate == True,
                AIAnalysis.analyzed_at >= datetime.utcnow() - timedelta(hours=24),
                ~AIAnalysis.id.in_(
                    db.query(SelectedPost.analysis_id)
                )
            )
        ).all()
        
        if not candidates:
            log_system_event(db, "WARNING", "content_selector", 
                            "No candidate content available for selection")
            db.close()
            return {"status": "no_candidates"}
        
        # Get historical patterns and learning weights
        patterns = get_historical_performance_patterns(db)
        weights = get_learning_weights(db)
        
        # Score and filter candidates
        scored_candidates = []
        
        for analysis in candidates:
            # Check diversity requirements
            if not check_diversity_requirements(db, analysis):
                continue
            
            # Check duplicate prevention
            if not check_duplicate_prevention(db, analysis):
                continue
            
            # Calculate selection score
            selection_score = calculate_selection_score(analysis, patterns, weights)
            
            scored_candidates.append({
                'analysis': analysis,
                'score': selection_score,
                'reason': f"Score: {selection_score:.2f}, Viral: {analysis.viral_potential}, DM: {analysis.dm_trigger}"
            })
        
        if not scored_candidates:
            log_system_event(db, "WARNING", "content_selector", 
                            "No candidates passed diversity and duplicate checks")
            db.close()
            return {"status": "no_valid_candidates"}
        
        # Sort by score and select top candidate
        scored_candidates.sort(key=lambda x: x['score'], reverse=True)
        selected_candidate = scored_candidates[0]
        
        # Create backup candidates (top 3)
        backup_posts = []
        for candidate in scored_candidates[1:4]:
            backup_posts.append({
                'analysis_id': str(candidate['analysis'].id),
                'score': candidate['score'],
                'title': candidate['analysis'].content.title
            })
        
        # Create selected post record
        selected_post = SelectedPost(
            content_id=selected_candidate['analysis'].content_id,
            analysis_id=selected_candidate['analysis'].id,
            selection_date=datetime.utcnow(),
            selection_score=selected_candidate['score'],
            selection_reason=selected_candidate['reason'],
            hook_used=0,  # Default to first hook
            scheduled_time=datetime.utcnow().replace(hour=settings.posting_hour, minute=0, second=0, microsecond=0),
            backup_posts=backup_posts
        )
        
        db.add(selected_post)
        db.commit()
        
        log_system_event(db, "INFO", "content_selector", 
                        f"Selected post for {today}: {selected_candidate['analysis'].content.title[:100]}")
        
        return {
            "status": "success",
            "selected_post_id": str(selected_post.id),
            "title": selected_candidate['analysis'].content.title,
            "score": selected_candidate['score'],
            "backup_count": len(backup_posts)
        }
        
    except Exception as e:
        logger.error(f"Content selection failed: {str(e)}")
        log_system_event(db, "ERROR", "content_selector", 
                        f"Content selection failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()


@celery_app.task(bind=True)
def manual_select_post(self, analysis_id: str):
    """Manually select a specific post for publishing"""
    db = SessionLocal()
    
    try:
        analysis = db.query(AIAnalysis).filter(AIAnalysis.id == analysis_id).first()
        
        if not analysis:
            return {"status": "error", "message": "Analysis not found"}
        
        # Check if already selected
        existing_selection = db.query(SelectedPost).filter(
            SelectedPost.analysis_id == analysis_id
        ).first()
        
        if existing_selection:
            return {"status": "error", "message": "Content already selected"}
        
        today = date.today()
        
        # Remove any existing selection for today
        existing_today = db.query(SelectedPost).filter(
            func.date(SelectedPost.selection_date) == today
        ).first()
        
        if existing_today:
            db.delete(existing_today)
        
        # Create new selection
        selected_post = SelectedPost(
            content_id=analysis.content_id,
            analysis_id=analysis.id,
            selection_date=datetime.utcnow(),
            selection_score=float(analysis.final_score),
            selection_reason="Manual selection",
            hook_used=0,
            scheduled_time=datetime.utcnow().replace(hour=settings.posting_hour, minute=0, second=0, microsecond=0),
            backup_posts=[]
        )
        
        db.add(selected_post)
        db.commit()
        
        log_system_event(db, "INFO", "content_selector", 
                        f"Manually selected post: {analysis.content.title[:100]}")
        
        return {
            "status": "success",
            "selected_post_id": str(selected_post.id),
            "title": analysis.content.title
        }
        
    except Exception as e:
        logger.error(f"Manual post selection failed: {str(e)}")
        log_system_event(db, "ERROR", "content_selector", 
                        f"Manual post selection failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()