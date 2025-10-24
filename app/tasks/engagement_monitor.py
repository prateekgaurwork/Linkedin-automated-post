import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
import json
import httpx
import google.generativeai as genai
from sqlalchemy.orm import Session
from sqlalchemy import and_, desc

from ..celery_app import celery_app
from ..database import SessionLocal
from ..models import PostedHistory, Opportunity, SystemLog
from ..config import settings

logger = logging.getLogger(__name__)

# Configure Gemini API
genai.configure(api_key=settings.google_gemini_api_key)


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


async def get_linkedin_post_comments(linkedin_post_id: str, access_token: str) -> List[Dict[str, Any]]:
    """Fetch comments from LinkedIn post"""
    
    if not access_token or not linkedin_post_id:
        return []
    
    # LinkedIn API endpoint for post comments
    url = f"https://api.linkedin.com/v2/socialActions/{linkedin_post_id}/comments"
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json"
    }
    
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(url, headers=headers, timeout=30.0)
            
            if response.status_code == 200:
                data = response.json()
                comments = []
                
                for comment in data.get("elements", []):
                    comment_data = {
                        "id": comment.get("id"),
                        "text": comment.get("message", {}).get("text", ""),
                        "author": comment.get("actor", ""),
                        "created_time": comment.get("created", {}).get("time", 0),
                        "likes_count": comment.get("likesSummary", {}).get("totalLikes", 0)
                    }
                    comments.append(comment_data)
                
                return comments
            else:
                logger.error(f"Failed to fetch comments: {response.status_code}")
                return []
                
    except Exception as e:
        logger.error(f"Error fetching LinkedIn comments: {str(e)}")
        return []


def classify_comment_intent(comment_text: str) -> Dict[str, Any]:
    """Classify comment intent and detect opportunities"""
    
    comment_lower = comment_text.lower()
    
    # Opportunity keywords
    job_keywords = [
        "hiring", "opportunity", "connect", "dm me", "reach out",
        "we're looking for", "interested in chatting", "let's talk",
        "would love to discuss", "open position", "job opening",
        "career opportunity", "interview", "resume", "portfolio"
    ]
    
    # Question indicators
    question_indicators = ["?", "how", "what", "when", "where", "why", "which"]
    
    # Agreement indicators
    agreement_indicators = [
        "agree", "exactly", "spot on", "absolutely", "definitely",
        "you're right", "great point", "well said", "couldn't agree more"
    ]
    
    # Critique indicators
    critique_indicators = [
        "disagree", "wrong", "not sure", "however", "but", "actually",
        "i think", "in my opinion", "different perspective"
    ]
    
    # Spam indicators
    spam_indicators = [
        "check out my", "follow me", "buy now", "click here",
        "amazing opportunity", "make money", "work from home"
    ]
    
    # Classify intent
    intent = "neutral"
    confidence = 0.5
    is_opportunity = False
    
    # Check for job opportunities
    if any(keyword in comment_lower for keyword in job_keywords):
        intent = "opportunity"
        is_opportunity = True
        confidence = 0.9
    
    # Check for questions
    elif any(indicator in comment_lower for indicator in question_indicators):
        intent = "question"
        confidence = 0.8
    
    # Check for agreement
    elif any(indicator in comment_lower for indicator in agreement_indicators):
        intent = "agreement"
        confidence = 0.7
    
    # Check for critique
    elif any(indicator in comment_lower for indicator in critique_indicators):
        intent = "critique"
        confidence = 0.6
    
    # Check for spam
    elif any(indicator in comment_lower for indicator in spam_indicators):
        intent = "spam"
        confidence = 0.9
    
    return {
        "intent": intent,
        "confidence": confidence,
        "is_opportunity": is_opportunity,
        "should_respond": intent in ["question", "agreement", "opportunity"] and intent != "spam"
    }


def generate_comment_response(original_post: str, comment_text: str, commenter_name: str, intent: str) -> Optional[str]:
    """Generate appropriate response to comment using AI"""
    
    if not settings.google_gemini_api_key:
        return None
    
    try:
        model = genai.GenerativeModel('gemini-2.0-flash-exp')
        
        prompt = f"""You are the LinkedIn post author responding to a comment. Be professional, engaging, and helpful.

ORIGINAL POST: {original_post[:500]}
COMMENT: {comment_text}
COMMENTER: {commenter_name}
COMMENT TYPE: {intent}

Generate a response that:
1. Acknowledges the commenter personally
2. Adds value (additional insight, resource, or perspective)
3. Is 2-4 sentences max
4. Encourages further discussion
5. Feels authentic and conversational (not robotic)
6. If it's a question, provides a helpful answer
7. If it's a critique, addresses it professionally
8. If it's an opportunity, responds appropriately

Tone: Professional but warm, knowledgeable but humble

Return only the response text, no additional formatting."""

        response = model.generate_content(prompt)
        
        if response.text:
            return response.text.strip()
        
        return None
        
    except Exception as e:
        logger.error(f"Error generating comment response: {str(e)}")
        return None


async def post_linkedin_comment_reply(post_id: str, comment_id: str, reply_text: str, access_token: str) -> bool:
    """Post a reply to a LinkedIn comment"""
    
    if not access_token or not post_id or not reply_text:
        return False
    
    # LinkedIn API endpoint for comment replies
    url = f"https://api.linkedin.com/v2/socialActions/{post_id}/comments"
    
    reply_data = {
        "actor": f"urn:li:person:{settings.linkedin_user_id}",
        "message": {
            "text": reply_text
        },
        "parentComment": comment_id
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
                json=reply_data,
                headers=headers,
                timeout=30.0
            )
            
            return response.status_code == 201
            
    except Exception as e:
        logger.error(f"Error posting LinkedIn reply: {str(e)}")
        return False


@celery_app.task(bind=True)
def monitor_comments(self):
    """Monitor comments on recent LinkedIn posts"""
    db = SessionLocal()
    
    try:
        # Get posts from the last 24 hours that need comment monitoring
        cutoff_time = datetime.utcnow() - timedelta(hours=24)
        
        recent_posts = db.query(PostedHistory).filter(
            and_(
                PostedHistory.posted_at >= cutoff_time,
                PostedHistory.linkedin_post_id.isnot(None)
            )
        ).order_by(desc(PostedHistory.posted_at)).all()
        
        if not recent_posts:
            log_system_event(db, "INFO", "engagement_monitor", 
                            "No recent posts to monitor")
            db.close()
            return {"status": "no_posts"}
        
        if not settings.linkedin_access_token:
            log_system_event(db, "WARNING", "engagement_monitor", 
                            "LinkedIn access token not configured")
            db.close()
            return {"status": "no_credentials"}
        
        total_comments_processed = 0
        total_replies_sent = 0
        opportunities_found = 0
        
        for post in recent_posts:
            try:
                # Fetch comments for this post
                comments = await get_linkedin_post_comments(
                    post.linkedin_post_id,
                    settings.linkedin_access_token
                )
                
                for comment in comments:
                    total_comments_processed += 1
                    
                    # Skip if we've already processed this comment
                    existing_opportunity = db.query(Opportunity).filter(
                        and_(
                            Opportunity.posted_history_id == post.id,
                            Opportunity.comment_text == comment["text"]
                        )
                    ).first()
                    
                    if existing_opportunity:
                        continue
                    
                    # Classify comment intent
                    classification = classify_comment_intent(comment["text"])
                    
                    # Check for opportunities
                    if classification["is_opportunity"]:
                        opportunity = Opportunity(
                            posted_history_id=post.id,
                            commenter_name=comment["author"],
                            comment_text=comment["text"],
                            opportunity_type="job_inquiry",
                            confidence_score=int(classification["confidence"] * 100),
                            status="new"
                        )
                        
                        db.add(opportunity)
                        opportunities_found += 1
                        
                        log_system_event(db, "INFO", "engagement_monitor", 
                                        f"Job opportunity detected from {comment['author']}")
                    
                    # Generate and send reply if appropriate
                    if classification["should_respond"] and classification["intent"] != "spam":
                        # Check daily reply limit
                        today_replies = db.query(SystemLog).filter(
                            and_(
                                SystemLog.component == "engagement_monitor",
                                SystemLog.message.contains("Sent reply"),
                                SystemLog.created_at >= datetime.utcnow().replace(hour=0, minute=0, second=0)
                            )
                        ).count()
                        
                        if today_replies >= settings.max_comment_replies_per_day:
                            log_system_event(db, "WARNING", "engagement_monitor", 
                                            "Daily comment reply limit reached")
                            break
                        
                        # Generate response
                        reply_text = generate_comment_response(
                            post.post_text,
                            comment["text"],
                            comment["author"],
                            classification["intent"]
                        )
                        
                        if reply_text:
                            # Post reply
                            success = await post_linkedin_comment_reply(
                                post.linkedin_post_id,
                                comment["id"],
                                reply_text,
                                settings.linkedin_access_token
                            )
                            
                            if success:
                                total_replies_sent += 1
                                log_system_event(db, "INFO", "engagement_monitor", 
                                                f"Sent reply to {comment['author']}: {reply_text[:100]}")
                            else:
                                log_system_event(db, "ERROR", "engagement_monitor", 
                                                f"Failed to send reply to {comment['author']}")
                
            except Exception as e:
                logger.error(f"Error monitoring post {post.linkedin_post_id}: {str(e)}")
                log_system_event(db, "ERROR", "engagement_monitor", 
                               f"Error monitoring post {post.linkedin_post_id}: {str(e)}")
        
        db.commit()
        
        log_system_event(db, "INFO", "engagement_monitor", 
                        f"Monitored {len(recent_posts)} posts, processed {total_comments_processed} comments, "
                        f"sent {total_replies_sent} replies, found {opportunities_found} opportunities")
        
        return {
            "status": "success",
            "posts_monitored": len(recent_posts),
            "comments_processed": total_comments_processed,
            "replies_sent": total_replies_sent,
            "opportunities_found": opportunities_found
        }
        
    except Exception as e:
        logger.error(f"Comment monitoring failed: {str(e)}")
        log_system_event(db, "ERROR", "engagement_monitor", 
                        f"Comment monitoring failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()


@celery_app.task(bind=True)
def respond_to_comment(self, posted_history_id: str, comment_text: str, commenter_name: str):
    """Manually respond to a specific comment"""
    db = SessionLocal()
    
    try:
        posted_history = db.query(PostedHistory).filter(
            PostedHistory.id == posted_history_id
        ).first()
        
        if not posted_history:
            return {"status": "error", "message": "Posted history not found"}
        
        if not settings.linkedin_access_token:
            return {"status": "error", "message": "No LinkedIn credentials"}
        
        # Classify comment
        classification = classify_comment_intent(comment_text)
        
        # Generate response
        reply_text = generate_comment_response(
            posted_history.post_text,
            comment_text,
            commenter_name,
            classification["intent"]
        )
        
        if not reply_text:
            return {"status": "error", "message": "Failed to generate response"}
        
        # Post reply (this would need the specific comment ID)
        # For now, just return the generated response
        log_system_event(db, "INFO", "engagement_monitor", 
                        f"Generated manual reply for {commenter_name}: {reply_text[:100]}")
        
        return {
            "status": "success",
            "reply_text": reply_text,
            "intent": classification["intent"],
            "confidence": classification["confidence"]
        }
        
    except Exception as e:
        logger.error(f"Manual comment response failed: {str(e)}")
        log_system_event(db, "ERROR", "engagement_monitor", 
                        f"Manual comment response failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()