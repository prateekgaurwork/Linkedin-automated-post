from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc, and_
from typing import List, Optional
from datetime import datetime, timedelta
import uuid

from ..database import get_db
from ..models import RawContent, AIAnalysis, SelectedPost, PostedHistory
from ..tasks.ai_analyzer import analyze_single_content
from ..tasks.content_selector import manual_select_post

router = APIRouter()


@router.get("/raw")
async def get_raw_content(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    source: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """Get raw scraped content"""
    query = db.query(RawContent)
    
    if source:
        query = query.filter(RawContent.source == source)
    
    content = query.order_by(desc(RawContent.scraped_at)).offset(skip).limit(limit).all()
    
    return {
        "content": [
            {
                "id": str(item.id),
                "source": item.source,
                "title": item.title,
                "content": item.content[:200] + "..." if len(item.content or "") > 200 else item.content,
                "url": item.url,
                "author": item.author,
                "published_at": item.published_at.isoformat() if item.published_at else None,
                "scraped_at": item.scraped_at.isoformat(),
                "engagement_score": item.engagement_score,
                "comments_count": item.comments_count,
                "shares_count": item.shares_count
            }
            for item in content
        ],
        "total": query.count()
    }


@router.get("/analyzed")
async def get_analyzed_content(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    passed_quality_gate: Optional[bool] = None,
    min_score: Optional[float] = None,
    db: Session = Depends(get_db)
):
    """Get AI-analyzed content"""
    query = db.query(AIAnalysis).join(RawContent)
    
    if passed_quality_gate is not None:
        query = query.filter(AIAnalysis.passed_quality_gate == passed_quality_gate)
    
    if min_score is not None:
        query = query.filter(AIAnalysis.final_score >= min_score)
    
    analyses = query.order_by(desc(AIAnalysis.analyzed_at)).offset(skip).limit(limit).all()
    
    return {
        "analyses": [
            {
                "id": str(analysis.id),
                "content_id": str(analysis.content_id),
                "title": analysis.content.title,
                "source": analysis.content.source,
                "viral_potential": analysis.viral_potential,
                "engagement_trigger": analysis.engagement_trigger,
                "controversy_level": analysis.controversy_level,
                "actionability": analysis.actionability,
                "emotional_impact": analysis.emotional_impact,
                "career_relevance": analysis.career_relevance,
                "timeliness": analysis.timeliness,
                "credibility": analysis.credibility,
                "uniqueness": analysis.uniqueness,
                "shareability": analysis.shareability,
                "comment_worthiness": analysis.comment_worthiness,
                "dm_trigger": analysis.dm_trigger,
                "final_score": float(analysis.final_score),
                "viral_hooks": analysis.viral_hooks,
                "linkedin_post_draft": analysis.linkedin_post_draft,
                "engagement_question": analysis.engagement_question,
                "target_audience": analysis.target_audience,
                "best_posting_time": analysis.best_posting_time,
                "passed_quality_gate": analysis.passed_quality_gate,
                "analyzed_at": analysis.analyzed_at.isoformat()
            }
            for analysis in analyses
        ],
        "total": query.count()
    }


@router.get("/selected")
async def get_selected_posts(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    db: Session = Depends(get_db)
):
    """Get selected posts for publishing"""
    selected_posts = db.query(SelectedPost).join(AIAnalysis).join(RawContent).order_by(
        desc(SelectedPost.selected_at)
    ).offset(skip).limit(limit).all()
    
    return {
        "selected_posts": [
            {
                "id": str(post.id),
                "content_title": post.content.title,
                "content_source": post.content.source,
                "selection_score": float(post.selection_score),
                "selection_reason": post.selection_reason,
                "hook_used": post.hook_used,
                "scheduled_time": post.scheduled_time.isoformat() if post.scheduled_time else None,
                "selected_at": post.selected_at.isoformat(),
                "analysis": {
                    "final_score": float(post.analysis.final_score),
                    "viral_potential": post.analysis.viral_potential,
                    "dm_trigger": post.analysis.dm_trigger,
                    "linkedin_post_draft": post.analysis.linkedin_post_draft
                },
                "backup_posts": post.backup_posts,
                "is_posted": bool(post.posted_history)
            }
            for post in selected_posts
        ]
    }


@router.get("/posted")
async def get_posted_history(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    db: Session = Depends(get_db)
):
    """Get posted content history"""
    posted_history = db.query(PostedHistory).join(SelectedPost).join(AIAnalysis).join(RawContent).order_by(
        desc(PostedHistory.posted_at)
    ).offset(skip).limit(limit).all()
    
    return {
        "posted_history": [
            {
                "id": str(post.id),
                "linkedin_post_id": post.linkedin_post_id,
                "posted_at": post.posted_at.isoformat() if post.posted_at else None,
                "post_text": post.post_text,
                "hook_variation": post.hook_variation,
                "source_url": post.source_url,
                "content_title": post.selected_post.content.title,
                "content_source": post.selected_post.content.source,
                "predicted_performance": post.predicted_performance,
                "performance_metrics_count": len(post.performance_metrics)
            }
            for post in posted_history
        ]
    }


@router.post("/analyze/{content_id}")
async def analyze_content(content_id: str, db: Session = Depends(get_db)):
    """Manually trigger AI analysis for specific content"""
    try:
        # Validate content exists
        content = db.query(RawContent).filter(RawContent.id == content_id).first()
        if not content:
            raise HTTPException(status_code=404, detail="Content not found")
        
        # Check if already analyzed
        existing_analysis = db.query(AIAnalysis).filter(AIAnalysis.content_id == content_id).first()
        if existing_analysis:
            raise HTTPException(status_code=400, detail="Content already analyzed")
        
        # Trigger analysis task
        task = analyze_single_content.delay(content_id)
        
        return {
            "message": "Analysis started",
            "task_id": task.id,
            "content_id": content_id,
            "content_title": content.title
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/select/{analysis_id}")
async def select_post(analysis_id: str, db: Session = Depends(get_db)):
    """Manually select a post for publishing"""
    try:
        # Validate analysis exists
        analysis = db.query(AIAnalysis).filter(AIAnalysis.id == analysis_id).first()
        if not analysis:
            raise HTTPException(status_code=404, detail="Analysis not found")
        
        # Check if already selected
        existing_selection = db.query(SelectedPost).filter(SelectedPost.analysis_id == analysis_id).first()
        if existing_selection:
            raise HTTPException(status_code=400, detail="Content already selected")
        
        # Trigger selection task
        task = manual_select_post.delay(analysis_id)
        
        return {
            "message": "Post selection started",
            "task_id": task.id,
            "analysis_id": analysis_id,
            "content_title": analysis.content.title
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/sources")
async def get_content_sources(db: Session = Depends(get_db)):
    """Get available content sources with statistics"""
    # Get source statistics
    source_stats = db.query(
        RawContent.source,
        db.func.count(RawContent.id).label('total_content'),
        db.func.avg(RawContent.engagement_score).label('avg_engagement'),
        db.func.max(RawContent.scraped_at).label('last_scraped')
    ).group_by(RawContent.source).all()
    
    return {
        "sources": [
            {
                "source": stat.source,
                "total_content": stat.total_content,
                "avg_engagement": float(stat.avg_engagement or 0),
                "last_scraped": stat.last_scraped.isoformat() if stat.last_scraped else None
            }
            for stat in source_stats
        ]
    }


@router.get("/pipeline-status")
async def get_pipeline_status(db: Session = Depends(get_db)):
    """Get content pipeline status"""
    # Get counts for last 24 hours
    last_24h = datetime.utcnow() - timedelta(hours=24)
    
    raw_content_count = db.query(RawContent).filter(RawContent.scraped_at >= last_24h).count()
    analyzed_count = db.query(AIAnalysis).filter(AIAnalysis.analyzed_at >= last_24h).count()
    quality_passed_count = db.query(AIAnalysis).filter(
        and_(
            AIAnalysis.analyzed_at >= last_24h,
            AIAnalysis.passed_quality_gate == True
        )
    ).count()
    
    # Get today's selection
    today_selection = db.query(SelectedPost).filter(
        db.func.date(SelectedPost.selection_date) == datetime.utcnow().date()
    ).first()
    
    # Get today's post
    today_post = db.query(PostedHistory).filter(
        db.func.date(PostedHistory.posted_at) == datetime.utcnow().date()
    ).first()
    
    return {
        "last_24_hours": {
            "content_scraped": raw_content_count,
            "content_analyzed": analyzed_count,
            "quality_gate_passed": quality_passed_count,
            "analysis_rate": round((analyzed_count / raw_content_count * 100) if raw_content_count > 0 else 0, 1),
            "quality_pass_rate": round((quality_passed_count / analyzed_count * 100) if analyzed_count > 0 else 0, 1)
        },
        "today": {
            "post_selected": bool(today_selection),
            "post_published": bool(today_post),
            "selected_post": {
                "id": str(today_selection.id),
                "title": today_selection.content.title,
                "score": float(today_selection.selection_score),
                "scheduled_time": today_selection.scheduled_time.isoformat() if today_selection.scheduled_time else None
            } if today_selection else None,
            "published_post": {
                "id": str(today_post.id),
                "linkedin_post_id": today_post.linkedin_post_id,
                "posted_at": today_post.posted_at.isoformat() if today_post.posted_at else None
            } if today_post else None
        }
    }