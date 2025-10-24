from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc, and_
from typing import List, Optional
from datetime import datetime, timedelta

from ..database import get_db
from ..models import Opportunity, PostedHistory, SelectedPost, AIAnalysis, RawContent
from ..tasks.engagement_monitor import respond_to_comment

router = APIRouter()


@router.get("/")
async def get_opportunities(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    status: Optional[str] = Query(None, regex="^(new|reviewed|responded)$"),
    opportunity_type: Optional[str] = None,
    days: int = Query(30, ge=1, le=90),
    db: Session = Depends(get_db)
):
    """Get flagged opportunities"""
    cutoff_date = datetime.utcnow() - timedelta(days=days)
    
    query = db.query(Opportunity).join(
        PostedHistory, Opportunity.posted_history_id == PostedHistory.id
    ).filter(
        Opportunity.flagged_at >= cutoff_date
    )
    
    if status:
        query = query.filter(Opportunity.status == status)
    
    if opportunity_type:
        query = query.filter(Opportunity.opportunity_type == opportunity_type)
    
    opportunities = query.order_by(desc(Opportunity.flagged_at)).offset(skip).limit(limit).all()
    
    return {
        "opportunities": [
            {
                "id": str(opp.id),
                "commenter_name": opp.commenter_name,
                "comment_text": opp.comment_text,
                "opportunity_type": opp.opportunity_type,
                "confidence_score": opp.confidence_score,
                "status": opp.status,
                "flagged_at": opp.flagged_at.isoformat(),
                "post_info": {
                    "linkedin_post_id": opp.posted_history.linkedin_post_id,
                    "posted_at": opp.posted_history.posted_at.isoformat() if opp.posted_history.posted_at else None,
                    "post_title": opp.posted_history.selected_post.content.title[:100],
                    "post_source": opp.posted_history.selected_post.content.source
                }
            }
            for opp in opportunities
        ],
        "total": query.count(),
        "summary": {
            "new_opportunities": query.filter(Opportunity.status == 'new').count(),
            "job_opportunities": query.filter(Opportunity.opportunity_type == 'job_inquiry').count()
        }
    }


@router.get("/job-inquiries")
async def get_job_inquiries(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    status: Optional[str] = Query(None, regex="^(new|reviewed|responded)$"),
    days: int = Query(30, ge=1, le=90),
    db: Session = Depends(get_db)
):
    """Get job inquiry opportunities specifically"""
    cutoff_date = datetime.utcnow() - timedelta(days=days)
    
    query = db.query(Opportunity).join(
        PostedHistory, Opportunity.posted_history_id == PostedHistory.id
    ).filter(
        and_(
            Opportunity.flagged_at >= cutoff_date,
            Opportunity.opportunity_type == 'job_inquiry'
        )
    )
    
    if status:
        query = query.filter(Opportunity.status == status)
    
    job_inquiries = query.order_by(desc(Opportunity.flagged_at)).offset(skip).limit(limit).all()
    
    return {
        "job_inquiries": [
            {
                "id": str(opp.id),
                "commenter_name": opp.commenter_name,
                "comment_text": opp.comment_text,
                "confidence_score": opp.confidence_score,
                "status": opp.status,
                "flagged_at": opp.flagged_at.isoformat(),
                "post_info": {
                    "linkedin_post_id": opp.posted_history.linkedin_post_id,
                    "posted_at": opp.posted_history.posted_at.isoformat() if opp.posted_history.posted_at else None,
                    "post_title": opp.posted_history.selected_post.content.title[:100],
                    "engagement_rate": "N/A"  # Would need to calculate from performance metrics
                }
            }
            for opp in job_inquiries
        ],
        "total": query.count()
    }


@router.get("/stats")
async def get_opportunity_stats(
    days: int = Query(30, ge=7, le=90),
    db: Session = Depends(get_db)
):
    """Get opportunity statistics"""
    cutoff_date = datetime.utcnow() - timedelta(days=days)
    
    # Total opportunities
    total_opportunities = db.query(Opportunity).filter(
        Opportunity.flagged_at >= cutoff_date
    ).count()
    
    # Job inquiries
    job_inquiries = db.query(Opportunity).filter(
        and_(
            Opportunity.flagged_at >= cutoff_date,
            Opportunity.opportunity_type == 'job_inquiry'
        )
    ).count()
    
    # Status breakdown
    status_breakdown = db.query(
        Opportunity.status,
        db.func.count(Opportunity.id).label('count')
    ).filter(
        Opportunity.flagged_at >= cutoff_date
    ).group_by(Opportunity.status).all()
    
    # Confidence score distribution
    confidence_breakdown = db.query(
        db.func.case(
            (Opportunity.confidence_score >= 80, 'high'),
            (Opportunity.confidence_score >= 60, 'medium'),
            else_='low'
        ).label('confidence_level'),
        db.func.count(Opportunity.id).label('count')
    ).filter(
        Opportunity.flagged_at >= cutoff_date
    ).group_by('confidence_level').all()
    
    # Daily opportunity trends
    daily_trends = db.query(
        db.func.date(Opportunity.flagged_at).label('date'),
        db.func.count(Opportunity.id).label('total_opportunities'),
        db.func.sum(
            db.func.case(
                (Opportunity.opportunity_type == 'job_inquiry', 1),
                else_=0
            )
        ).label('job_inquiries')
    ).filter(
        Opportunity.flagged_at >= cutoff_date
    ).group_by(
        db.func.date(Opportunity.flagged_at)
    ).order_by(
        db.func.date(Opportunity.flagged_at)
    ).all()
    
    # Posts published in the same period for rate calculation
    posts_published = db.query(PostedHistory).filter(
        PostedHistory.posted_at >= cutoff_date
    ).count()
    
    return {
        "period_days": days,
        "summary": {
            "total_opportunities": total_opportunities,
            "job_inquiries": job_inquiries,
            "posts_published": posts_published,
            "opportunity_rate": round((total_opportunities / posts_published) if posts_published > 0 else 0, 2),
            "job_inquiry_rate": round((job_inquiries / posts_published) if posts_published > 0 else 0, 2)
        },
        "status_breakdown": {
            status.status: status.count for status in status_breakdown
        },
        "confidence_breakdown": {
            conf.confidence_level: conf.count for conf in confidence_breakdown
        },
        "daily_trends": [
            {
                "date": trend.date.isoformat(),
                "total_opportunities": trend.total_opportunities,
                "job_inquiries": int(trend.job_inquiries or 0)
            }
            for trend in daily_trends
        ]
    }


@router.put("/{opportunity_id}/status")
async def update_opportunity_status(
    opportunity_id: str,
    status: str,
    db: Session = Depends(get_db)
):
    """Update opportunity status"""
    if status not in ['new', 'reviewed', 'responded']:
        raise HTTPException(status_code=400, detail="Invalid status")
    
    opportunity = db.query(Opportunity).filter(Opportunity.id == opportunity_id).first()
    
    if not opportunity:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    
    opportunity.status = status
    db.commit()
    
    return {
        "message": "Status updated successfully",
        "opportunity_id": opportunity_id,
        "new_status": status,
        "updated_at": datetime.utcnow().isoformat()
    }


@router.post("/{opportunity_id}/respond")
async def respond_to_opportunity(
    opportunity_id: str,
    db: Session = Depends(get_db)
):
    """Generate and optionally send response to opportunity comment"""
    opportunity = db.query(Opportunity).filter(Opportunity.id == opportunity_id).first()
    
    if not opportunity:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    
    try:
        # Generate response using AI
        task = respond_to_comment.delay(
            str(opportunity.posted_history_id),
            opportunity.comment_text,
            opportunity.commenter_name
        )
        
        # Update status to responded
        opportunity.status = 'responded'
        db.commit()
        
        return {
            "message": "Response generation started",
            "task_id": task.id,
            "opportunity_id": opportunity_id,
            "status": "started"
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/top-posts-for-opportunities")
async def get_top_opportunity_generating_posts(
    limit: int = Query(10, ge=1, le=20),
    days: int = Query(30, ge=7, le=90),
    db: Session = Depends(get_db)
):
    """Get posts that generated the most opportunities"""
    cutoff_date = datetime.utcnow() - timedelta(days=days)
    
    top_posts = db.query(
        PostedHistory,
        AIAnalysis,
        RawContent,
        db.func.count(Opportunity.id).label('opportunity_count'),
        db.func.sum(
            db.func.case(
                (Opportunity.opportunity_type == 'job_inquiry', 1),
                else_=0
            )
        ).label('job_inquiry_count')
    ).join(
        SelectedPost, PostedHistory.selected_post_id == SelectedPost.id
    ).join(
        AIAnalysis, SelectedPost.analysis_id == AIAnalysis.id
    ).join(
        RawContent, AIAnalysis.content_id == RawContent.id
    ).outerjoin(
        Opportunity, PostedHistory.id == Opportunity.posted_history_id
    ).filter(
        PostedHistory.posted_at >= cutoff_date
    ).group_by(
        PostedHistory.id, AIAnalysis.id, RawContent.id
    ).order_by(
        desc('opportunity_count')
    ).limit(limit).all()
    
    return {
        "top_posts": [
            {
                "post_id": str(post.PostedHistory.id),
                "linkedin_post_id": post.PostedHistory.linkedin_post_id,
                "title": post.RawContent.title,
                "source": post.RawContent.source,
                "posted_at": post.PostedHistory.posted_at.isoformat() if post.PostedHistory.posted_at else None,
                "opportunity_count": post.opportunity_count,
                "job_inquiry_count": int(post.job_inquiry_count or 0),
                "ai_scores": {
                    "viral_potential": post.AIAnalysis.viral_potential,
                    "dm_trigger": post.AIAnalysis.dm_trigger,
                    "final_score": float(post.AIAnalysis.final_score)
                }
            }
            for post in top_posts
        ]
    }


@router.get("/recent")
async def get_recent_opportunities(
    hours: int = Query(24, ge=1, le=168),
    db: Session = Depends(get_db)
):
    """Get recent opportunities (last N hours)"""
    cutoff_time = datetime.utcnow() - timedelta(hours=hours)
    
    recent_opportunities = db.query(Opportunity).join(
        PostedHistory, Opportunity.posted_history_id == PostedHistory.id
    ).filter(
        Opportunity.flagged_at >= cutoff_time
    ).order_by(desc(Opportunity.flagged_at)).all()
    
    return {
        "recent_opportunities": [
            {
                "id": str(opp.id),
                "commenter_name": opp.commenter_name,
                "comment_text": opp.comment_text[:200] + "..." if len(opp.comment_text) > 200 else opp.comment_text,
                "opportunity_type": opp.opportunity_type,
                "confidence_score": opp.confidence_score,
                "status": opp.status,
                "flagged_at": opp.flagged_at.isoformat(),
                "hours_ago": round((datetime.utcnow() - opp.flagged_at).total_seconds() / 3600, 1),
                "post_title": opp.posted_history.selected_post.content.title[:100]
            }
            for opp in recent_opportunities
        ],
        "total": len(recent_opportunities),
        "hours_covered": hours
    }