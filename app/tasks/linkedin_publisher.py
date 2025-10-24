import logging
from datetime import datetime, date
from typing import Dict, Any, Optional
import json
import httpx
from sqlalchemy.orm import Session
from sqlalchemy import func

from ..celery_app import celery_app
from ..database import SessionLocal
from ..models import SelectedPost, PostedHistory, SystemLog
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


def format_linkedin_post(selected_post: SelectedPost, hook_index: int = 0) -> str:
    """Format the LinkedIn post with selected hook"""
    analysis = selected_post.analysis
    
    # Get the selected hook
    hooks = analysis.viral_hooks or []
    if isinstance(hooks, list) and len(hooks) > hook_index:
        hook = hooks[hook_index]
    else:
        hook = "What if everything you know about this topic is changing?"
    
    # Use the generated LinkedIn post draft or create a default one
    if analysis.linkedin_post_draft:
        post_text = analysis.linkedin_post_draft
        
        # Replace placeholder hook if present
        if post_text.startswith('[HOOK'):
            lines = post_text.split('\n')
            lines[0] = hook
            post_text = '\n'.join(lines)
    else:
        # Create default post structure
        post_text = f"""{hook}

The latest developments in {analysis.content.source.replace('_', ' ').title()} are reshaping how we work and think.

Key insight: {analysis.content.title}

Key insight: This trend is accelerating faster than most people realize.

Key insight: Early adopters will have a significant advantage.

Here's my take: Those who pay attention to these signals today will lead tomorrow's conversations.

{analysis.engagement_question or "What's your take on this development?"}

#AI #FutureOfWork #Innovation #CareerGrowth"""
    
    # Ensure post is within LinkedIn's character limits (3000 max, but aim for 1200-1500)
    if len(post_text) > 2800:
        post_text = post_text[:2800] + "..."
    
    return post_text


async def publish_to_linkedin(post_text: str, linkedin_user_id: str, access_token: str) -> Dict[str, Any]:
    """Publish post to LinkedIn using API v2"""
    
    if not access_token or not linkedin_user_id:
        return {"success": False, "error": "Missing LinkedIn credentials"}
    
    # LinkedIn API v2 endpoint for posts
    url = "https://api.linkedin.com/v2/ugcPosts"
    
    # Prepare the post data
    post_data = {
        "author": f"urn:li:person:{linkedin_user_id}",
        "lifecycleState": "PUBLISHED",
        "specificContent": {
            "com.linkedin.ugc.ShareContent": {
                "shareCommentary": {
                    "text": post_text
                },
                "shareMediaCategory": "NONE"
            }
        },
        "visibility": {
            "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
        }
    }
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0"
    }
    
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                url,
                json=post_data,
                headers=headers,
                timeout=30.0
            )
            
            if response.status_code == 201:
                # Success - extract post ID from response
                response_data = response.json()
                post_id = response_data.get("id", "")
                
                return {
                    "success": True,
                    "linkedin_post_id": post_id,
                    "response": response_data
                }
            else:
                return {
                    "success": False,
                    "error": f"LinkedIn API error: {response.status_code}",
                    "response": response.text
                }
                
    except Exception as e:
        return {
            "success": False,
            "error": f"Request failed: {str(e)}"
        }


@celery_app.task(bind=True)
def publish_selected_post(self):
    """Publish today's selected post to LinkedIn"""
    db = SessionLocal()
    
    try:
        today = date.today()
        
        # Check if already posted today
        existing_post = db.query(PostedHistory).filter(
            func.date(PostedHistory.posted_at) == today
        ).first()
        
        if existing_post:
            log_system_event(db, "INFO", "linkedin_publisher", 
                            f"Already posted today: {existing_post.linkedin_post_id}")
            db.close()
            return {"status": "already_posted", "post_id": existing_post.linkedin_post_id}
        
        # Get today's selected post
        selected_post = db.query(SelectedPost).filter(
            func.date(SelectedPost.selection_date) == today
        ).first()
        
        if not selected_post:
            log_system_event(db, "ERROR", "linkedin_publisher", 
                            "No post selected for today")
            db.close()
            return {"status": "no_post_selected"}
        
        # Check LinkedIn credentials
        if not settings.linkedin_access_token or not settings.linkedin_user_id:
            log_system_event(db, "ERROR", "linkedin_publisher", 
                            "LinkedIn credentials not configured")
            db.close()
            return {"status": "error", "message": "No LinkedIn credentials"}
        
        # Format the post
        hook_index = selected_post.hook_used or 0
        post_text = format_linkedin_post(selected_post, hook_index)
        
        # Publish to LinkedIn
        result = await publish_to_linkedin(
            post_text,
            settings.linkedin_user_id,
            settings.linkedin_access_token
        )
        
        if result["success"]:
            # Create posted history record
            posted_history = PostedHistory(
                selected_post_id=selected_post.id,
                linkedin_post_id=result["linkedin_post_id"],
                posted_at=datetime.utcnow(),
                post_text=post_text,
                hook_variation=hook_index,
                predicted_performance={
                    "viral_potential": selected_post.analysis.viral_potential,
                    "engagement_trigger": selected_post.analysis.engagement_trigger,
                    "dm_trigger": selected_post.analysis.dm_trigger,
                    "final_score": float(selected_post.analysis.final_score)
                },
                source_url=selected_post.content.url
            )
            
            db.add(posted_history)
            db.commit()
            
            log_system_event(db, "INFO", "linkedin_publisher", 
                            f"Successfully posted to LinkedIn: {result['linkedin_post_id']}")
            
            return {
                "status": "success",
                "linkedin_post_id": result["linkedin_post_id"],
                "posted_history_id": str(posted_history.id),
                "post_text_length": len(post_text)
            }
        else:
            # Try backup post if primary fails
            backup_posts = selected_post.backup_posts or []
            
            if backup_posts:
                log_system_event(db, "WARNING", "linkedin_publisher", 
                                f"Primary post failed, trying backup: {result['error']}")
                
                # Try first backup
                backup_analysis_id = backup_posts[0].get("analysis_id")
                if backup_analysis_id:
                    # This would require implementing backup post selection
                    # For now, just log the failure
                    pass
            
            log_system_event(db, "ERROR", "linkedin_publisher", 
                            f"Failed to publish to LinkedIn: {result['error']}")
            
            return {
                "status": "error",
                "message": result["error"],
                "response": result.get("response")
            }
        
    except Exception as e:
        logger.error(f"LinkedIn publishing failed: {str(e)}")
        log_system_event(db, "ERROR", "linkedin_publisher", 
                        f"LinkedIn publishing failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()


@celery_app.task(bind=True)
def publish_manual_post(self, selected_post_id: str, hook_index: int = 0):
    """Manually publish a specific selected post"""
    db = SessionLocal()
    
    try:
        selected_post = db.query(SelectedPost).filter(
            SelectedPost.id == selected_post_id
        ).first()
        
        if not selected_post:
            return {"status": "error", "message": "Selected post not found"}
        
        # Check if already posted
        existing_post = db.query(PostedHistory).filter(
            PostedHistory.selected_post_id == selected_post_id
        ).first()
        
        if existing_post:
            return {"status": "error", "message": "Post already published"}
        
        # Check LinkedIn credentials
        if not settings.linkedin_access_token or not settings.linkedin_user_id:
            return {"status": "error", "message": "No LinkedIn credentials"}
        
        # Format the post
        post_text = format_linkedin_post(selected_post, hook_index)
        
        # Publish to LinkedIn
        result = await publish_to_linkedin(
            post_text,
            settings.linkedin_user_id,
            settings.linkedin_access_token
        )
        
        if result["success"]:
            # Create posted history record
            posted_history = PostedHistory(
                selected_post_id=selected_post.id,
                linkedin_post_id=result["linkedin_post_id"],
                posted_at=datetime.utcnow(),
                post_text=post_text,
                hook_variation=hook_index,
                predicted_performance={
                    "viral_potential": selected_post.analysis.viral_potential,
                    "engagement_trigger": selected_post.analysis.engagement_trigger,
                    "dm_trigger": selected_post.analysis.dm_trigger,
                    "final_score": float(selected_post.analysis.final_score)
                },
                source_url=selected_post.content.url
            )
            
            db.add(posted_history)
            db.commit()
            
            log_system_event(db, "INFO", "linkedin_publisher", 
                            f"Manually published to LinkedIn: {result['linkedin_post_id']}")
            
            return {
                "status": "success",
                "linkedin_post_id": result["linkedin_post_id"],
                "posted_history_id": str(posted_history.id)
            }
        else:
            log_system_event(db, "ERROR", "linkedin_publisher", 
                            f"Manual publish failed: {result['error']}")
            
            return {
                "status": "error",
                "message": result["error"]
            }
        
    except Exception as e:
        logger.error(f"Manual LinkedIn publishing failed: {str(e)}")
        log_system_event(db, "ERROR", "linkedin_publisher", 
                        f"Manual LinkedIn publishing failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()


@celery_app.task(bind=True)
def test_linkedin_connection(self):
    """Test LinkedIn API connection"""
    db = SessionLocal()
    
    try:
        if not settings.linkedin_access_token or not settings.linkedin_user_id:
            return {"status": "error", "message": "No LinkedIn credentials configured"}
        
        # Test API connection by getting user profile
        url = f"https://api.linkedin.com/v2/people/(id:{settings.linkedin_user_id})"
        
        headers = {
            "Authorization": f"Bearer {settings.linkedin_access_token}",
            "Content-Type": "application/json"
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.get(url, headers=headers, timeout=10.0)
            
            if response.status_code == 200:
                profile_data = response.json()
                
                log_system_event(db, "INFO", "linkedin_publisher", 
                                "LinkedIn API connection test successful")
                
                return {
                    "status": "success",
                    "message": "LinkedIn API connection working",
                    "profile": {
                        "id": profile_data.get("id"),
                        "firstName": profile_data.get("localizedFirstName"),
                        "lastName": profile_data.get("localizedLastName")
                    }
                }
            else:
                log_system_event(db, "ERROR", "linkedin_publisher", 
                                f"LinkedIn API test failed: {response.status_code}")
                
                return {
                    "status": "error",
                    "message": f"LinkedIn API error: {response.status_code}",
                    "response": response.text
                }
        
    except Exception as e:
        logger.error(f"LinkedIn connection test failed: {str(e)}")
        log_system_event(db, "ERROR", "linkedin_publisher", 
                        f"LinkedIn connection test failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()