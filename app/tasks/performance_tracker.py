import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
import httpx
from sqlalchemy.orm import Session
from sqlalchemy import and_, desc, func

from ..celery_app import celery_app
from ..database import SessionLocal
from ..models import PostedHistory, PerformanceMetrics, SystemLog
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


async def get_linkedin_post_analytics(linkedin_post_id: str, access_token: str) -> Dict[str, Any]:
    """Fetch analytics data for a LinkedIn post"""
    
    if not access_token or not linkedin_post_id:
        return {}
    
    # LinkedIn API endpoint for post analytics
    # Note: This is a simplified version - actual LinkedIn API may require different endpoints
    url = f"https://api.linkedin.com/v2/socialActions/{linkedin_post_id}"
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json"
    }
    
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(url, headers=headers, timeout=30.0)
            
            if response.status_code == 200:
                data = response.json()
                
                # Extract metrics from response
                metrics = {
                    "impressions": data.get("impressions", 0),
                    "reactions": data.get("likesSummary", {}).get("totalLikes", 0),
                    "comments": data.get("commentsSummary", {}).get("totalComments", 0),
                    "shares": data.get("sharesSummary", {}).get("totalShares", 0),
                    "clicks": data.get("clicksSummary", {}).get("totalClicks", 0)
                }
                
                return metrics
            else:
                logger.error(f"Failed to fetch post analytics: {response.status_code}")
                return {}
                
    except Exception as e:
        logger.error(f"Error fetching LinkedIn post analytics: {str(e)}")
        return {}


def calculate_engagement_rate(impressions: int, reactions: int, comments: int, shares: int) -> float:
    """Calculate engagement rate"""
    if impressions == 0:
        return 0.0
    
    total_engagements = reactions + comments + shares
    return round((total_engagements / impressions) * 100, 2)


def calculate_viral_coefficient(shares: int, impressions: int) -> float:
    """Calculate viral coefficient (shares per impression)"""
    if impressions == 0:
        return 0.0
    
    return round((shares / impressions) * 100, 2)


@celery_app.task(bind=True)
def track_performance(self):
    """Track performance metrics for recent posts"""
    db = SessionLocal()
    
    try:
        # Get posts from the last 72 hours for tracking
        cutoff_time = datetime.utcnow() - timedelta(hours=72)
        
        recent_posts = db.query(PostedHistory).filter(
            and_(
                PostedHistory.posted_at >= cutoff_time,
                PostedHistory.linkedin_post_id.isnot(None)
            )
        ).order_by(desc(PostedHistory.posted_at)).all()
        
        if not recent_posts:
            log_system_event(db, "INFO", "performance_tracker", 
                            "No recent posts to track")
            db.close()
            return {"status": "no_posts"}
        
        if not settings.linkedin_access_token:
            log_system_event(db, "WARNING", "performance_tracker", 
                            "LinkedIn access token not configured")
            db.close()
            return {"status": "no_credentials"}
        
        tracked_posts = 0
        total_metrics_collected = 0
        
        for post in recent_posts:
            try:
                # Calculate hours since post
                hours_since_post = int((datetime.utcnow() - post.posted_at).total_seconds() / 3600)
                
                # Check if we already have recent metrics for this timeframe
                existing_metric = db.query(PerformanceMetrics).filter(
                    and_(
                        PerformanceMetrics.posted_history_id == post.id,
                        PerformanceMetrics.hours_since_post == hours_since_post
                    )
                ).first()
                
                if existing_metric:
                    continue  # Skip if we already have metrics for this hour
                
                # Fetch current analytics
                analytics = await get_linkedin_post_analytics(
                    post.linkedin_post_id,
                    settings.linkedin_access_token
                )
                
                if analytics:
                    # Calculate derived metrics
                    engagement_rate = calculate_engagement_rate(
                        analytics.get("impressions", 0),
                        analytics.get("reactions", 0),
                        analytics.get("comments", 0),
                        analytics.get("shares", 0)
                    )
                    
                    # Create performance metrics record
                    metrics = PerformanceMetrics(
                        posted_history_id=post.id,
                        checked_at=datetime.utcnow(),
                        hours_since_post=hours_since_post,
                        impressions=analytics.get("impressions", 0),
                        reactions=analytics.get("reactions", 0),
                        comments=analytics.get("comments", 0),
                        shares=analytics.get("shares", 0),
                        engagement_rate=engagement_rate,
                        profile_views_spike=0,  # Would need separate API call
                        connection_requests=0   # Would need separate API call
                    )
                    
                    db.add(metrics)
                    total_metrics_collected += 1
                    
                    # Log significant performance milestones
                    if analytics.get("impressions", 0) >= 10000:
                        log_system_event(db, "INFO", "performance_tracker", 
                                        f"Post reached 10K+ impressions: {post.linkedin_post_id}")
                    
                    if engagement_rate >= 3.0:
                        log_system_event(db, "INFO", "performance_tracker", 
                                        f"Post achieved 3%+ engagement rate: {post.linkedin_post_id}")
                
                tracked_posts += 1
                
            except Exception as e:
                logger.error(f"Error tracking post {post.linkedin_post_id}: {str(e)}")
                log_system_event(db, "ERROR", "performance_tracker", 
                               f"Error tracking post {post.linkedin_post_id}: {str(e)}")
        
        db.commit()
        
        log_system_event(db, "INFO", "performance_tracker", 
                        f"Tracked {tracked_posts} posts, collected {total_metrics_collected} new metrics")
        
        return {
            "status": "success",
            "posts_tracked": tracked_posts,
            "metrics_collected": total_metrics_collected
        }
        
    except Exception as e:
        logger.error(f"Performance tracking failed: {str(e)}")
        log_system_event(db, "ERROR", "performance_tracker", 
                        f"Performance tracking failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()


@celery_app.task(bind=True)
def analyze_post_performance(self, posted_history_id: str):
    """Analyze performance of a specific post after 72 hours"""
    db = SessionLocal()
    
    try:
        posted_history = db.query(PostedHistory).filter(
            PostedHistory.id == posted_history_id
        ).first()
        
        if not posted_history:
            return {"status": "error", "message": "Posted history not found"}
        
        # Get all performance metrics for this post
        metrics = db.query(PerformanceMetrics).filter(
            PerformanceMetrics.posted_history_id == posted_history_id
        ).order_by(PerformanceMetrics.hours_since_post).all()
        
        if not metrics:
            return {"status": "error", "message": "No performance metrics found"}
        
        # Get final metrics (latest available)
        final_metrics = metrics[-1]
        
        # Calculate performance summary
        performance_summary = {
            "total_impressions": final_metrics.impressions,
            "total_reactions": final_metrics.reactions,
            "total_comments": final_metrics.comments,
            "total_shares": final_metrics.shares,
            "final_engagement_rate": float(final_metrics.engagement_rate),
            "viral_coefficient": calculate_viral_coefficient(
                final_metrics.shares, final_metrics.impressions
            ),
            "hours_tracked": final_metrics.hours_since_post,
            "peak_engagement_hour": 0
        }
        
        # Find peak engagement hour
        if len(metrics) > 1:
            peak_metric = max(metrics, key=lambda m: m.engagement_rate or 0)
            performance_summary["peak_engagement_hour"] = peak_metric.hours_since_post
        
        # Compare to predictions
        predicted_performance = posted_history.predicted_performance or {}
        
        performance_vs_prediction = {
            "impressions_vs_predicted": "unknown",
            "engagement_vs_predicted": "unknown",
            "exceeded_expectations": False
        }
        
        # Simple performance classification
        if final_metrics.impressions >= 10000:
            performance_vs_prediction["impressions_vs_predicted"] = "exceeded"
        elif final_metrics.impressions >= 5000:
            performance_vs_prediction["impressions_vs_predicted"] = "met"
        else:
            performance_vs_prediction["impressions_vs_predicted"] = "below"
        
        if final_metrics.engagement_rate >= 3.0:
            performance_vs_prediction["engagement_vs_predicted"] = "exceeded"
            performance_vs_prediction["exceeded_expectations"] = True
        elif final_metrics.engagement_rate >= 1.5:
            performance_vs_prediction["engagement_vs_predicted"] = "met"
        else:
            performance_vs_prediction["engagement_vs_predicted"] = "below"
        
        # Log performance analysis
        log_system_event(db, "INFO", "performance_tracker", 
                        f"Post performance analysis: {final_metrics.impressions} impressions, "
                        f"{final_metrics.engagement_rate}% engagement rate")
        
        return {
            "status": "success",
            "performance_summary": performance_summary,
            "performance_vs_prediction": performance_vs_prediction,
            "post_title": posted_history.selected_post.content.title[:100]
        }
        
    except Exception as e:
        logger.error(f"Post performance analysis failed: {str(e)}")
        log_system_event(db, "ERROR", "performance_tracker", 
                        f"Post performance analysis failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()


@celery_app.task(bind=True)
def get_performance_dashboard_data(self):
    """Get performance data for dashboard"""
    db = SessionLocal()
    
    try:
        # Get performance data for last 30 days
        thirty_days_ago = datetime.utcnow() - timedelta(days=30)
        
        # Get recent posts with their latest metrics
        recent_posts_query = db.query(
            PostedHistory,
            func.max(PerformanceMetrics.impressions).label('max_impressions'),
            func.max(PerformanceMetrics.engagement_rate).label('max_engagement_rate'),
            func.max(PerformanceMetrics.reactions).label('max_reactions'),
            func.max(PerformanceMetrics.comments).label('max_comments'),
            func.max(PerformanceMetrics.shares).label('max_shares')
        ).join(
            PerformanceMetrics, PostedHistory.id == PerformanceMetrics.posted_history_id
        ).filter(
            PostedHistory.posted_at >= thirty_days_ago
        ).group_by(
            PostedHistory.id
        ).order_by(
            desc(PostedHistory.posted_at)
        ).all()
        
        dashboard_data = {
            "total_posts": len(recent_posts_query),
            "total_impressions": 0,
            "average_engagement_rate": 0.0,
            "best_performing_post": None,
            "worst_performing_post": None,
            "daily_performance": [],
            "engagement_trends": []
        }
        
        if recent_posts_query:
            total_impressions = sum(post.max_impressions or 0 for post in recent_posts_query)
            total_engagement = sum(post.max_engagement_rate or 0 for post in recent_posts_query)
            
            dashboard_data["total_impressions"] = total_impressions
            dashboard_data["average_engagement_rate"] = round(
                total_engagement / len(recent_posts_query), 2
            )
            
            # Find best and worst performing posts
            best_post = max(recent_posts_query, 
                          key=lambda p: (p.max_impressions or 0) * (p.max_engagement_rate or 0))
            worst_post = min(recent_posts_query, 
                           key=lambda p: (p.max_impressions or 0) * (p.max_engagement_rate or 0))
            
            dashboard_data["best_performing_post"] = {
                "title": best_post.PostedHistory.selected_post.content.title[:100],
                "impressions": best_post.max_impressions,
                "engagement_rate": float(best_post.max_engagement_rate or 0),
                "posted_at": best_post.PostedHistory.posted_at.isoformat()
            }
            
            dashboard_data["worst_performing_post"] = {
                "title": worst_post.PostedHistory.selected_post.content.title[:100],
                "impressions": worst_post.max_impressions,
                "engagement_rate": float(worst_post.max_engagement_rate or 0),
                "posted_at": worst_post.PostedHistory.posted_at.isoformat()
            }
        
        return {
            "status": "success",
            "dashboard_data": dashboard_data
        }
        
    except Exception as e:
        logger.error(f"Dashboard data retrieval failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()