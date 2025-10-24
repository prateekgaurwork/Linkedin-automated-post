import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List
import json
import google.generativeai as genai
from sqlalchemy.orm import Session
from sqlalchemy import and_

from ..celery_app import celery_app
from ..database import SessionLocal
from ..models import RawContent, AIAnalysis, SystemLog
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


def create_analysis_prompt(content: RawContent) -> str:
    """Create the analysis prompt for Gemini API"""
    hours_old = (datetime.utcnow() - content.scraped_at).total_seconds() / 3600
    
    prompt = f"""You are an elite LinkedIn growth strategist who has grown 50+ profiles to 100K+ followers. You understand viral psychology, LinkedIn algorithm mechanics, and professional audience behavior.

Analyze this content for LinkedIn posting potential:

TITLE: {content.title}
SOURCE: {content.source}
CONTENT: {content.content}
CURRENT ENGAGEMENT: {content.engagement_score} upvotes/likes, {content.comments_count} comments
AGE: {hours_old:.1f} hours old
URL: {content.url}

Rate this content on 12 critical dimensions (0-10 scale):

1. VIRAL POTENTIAL: How likely is this to get 10K+ impressions?
2. ENGAGEMENT TRIGGER: Does this make people NEED to comment?
3. CONTROVERSY LEVEL: Provokes debate? (5-7 is ideal)
4. ACTIONABILITY: Can readers apply this immediately?
5. EMOTIONAL IMPACT: Does this inspire/shock/excite?
6. CAREER RELEVANCE: Will this help someone's job/business?
7. TIMELINESS: Is this a breaking trend RIGHT NOW?
8. CREDIBILITY: Is the source trustworthy?
9. UNIQUENESS: Is this a fresh angle/new information?
10. SHAREABILITY: Would people repost this?
11. COMMENT-WORTHINESS: Will this generate discussion?
12. DM TRIGGER: Will people reach out to ME after reading?

Additionally, identify:

PRIMARY EMOTION: curiosity/fear/inspiration/FOMO/controversy/ambition
TARGET AUDIENCE: (be specific: "mid-level product managers" not "professionals")
BUSINESS IMPACT: How does this affect careers/companies?
CONTRARIAN ANGLE: What's the unexpected/counterintuitive take?
HOOK POTENTIAL: Rate the "scroll-stopping" power (0-10)
TREND ALIGNMENT: Is this part of a bigger movement?
KEYWORD GOLDMINE: List 5 keywords LinkedIn algorithm will love
CONTENT TYPE: news/opinion/how-to/prediction/case-study/controversial-take

Then generate:

3 VIRAL HOOKS (each max 2 lines):
- Hook 1: Provocative question that challenges assumptions
- Hook 2: Shocking statistic or bold prediction
- Hook 3: Contrarian statement that makes people stop scrolling

COMPLETE LINKEDIN POST (1200-1500 characters):
Follow this exact structure:

[HOOK - 2 lines max, must stop mid-scroll]

[Whitespace]

[Context paragraph - why this matters NOW]

[Whitespace]

[Key Insight #1 with specific detail/number]

[Whitespace]

[Key Insight #2 with specific detail/number]

[Whitespace]

[Key Insight #3 with specific detail/number]

[Whitespace]

[Personal take or contrarian opinion - this is YOUR voice]

[Whitespace]

[Specific, engaging question that requires thoughtful answers]

[Whitespace]

#Hashtag1 #Hashtag2 #Hashtag3 #Hashtag4

ENGAGEMENT QUESTION: (Specific question designed to get 50+ comments)

BEST POSTING TIME: morning/midday/evening (based on content type)

DM OPPORTUNITY SCORE: (0-10) How likely will this make people want to hire/contact me?

Return response as JSON with all scores and generated content."""

    return prompt


def parse_gemini_response(response_text: str) -> Dict[str, Any]:
    """Parse Gemini API response and extract structured data"""
    try:
        # Try to parse as JSON first
        if response_text.strip().startswith('{'):
            return json.loads(response_text)
        
        # If not JSON, parse manually
        lines = response_text.split('\n')
        result = {}
        
        # Extract scores (looking for patterns like "1. VIRAL POTENTIAL: 8")
        scores = {}
        for line in lines:
            line = line.strip()
            if line and any(keyword in line.upper() for keyword in [
                'VIRAL POTENTIAL', 'ENGAGEMENT TRIGGER', 'CONTROVERSY LEVEL',
                'ACTIONABILITY', 'EMOTIONAL IMPACT', 'CAREER RELEVANCE',
                'TIMELINESS', 'CREDIBILITY', 'UNIQUENESS', 'SHAREABILITY',
                'COMMENT-WORTHINESS', 'DM TRIGGER'
            ]):
                # Extract score from line
                parts = line.split(':')
                if len(parts) >= 2:
                    try:
                        score = int(''.join(filter(str.isdigit, parts[1][:5])))
                        if 0 <= score <= 10:
                            key = parts[0].split('.')[-1].strip().lower().replace(' ', '_').replace('-', '_')
                            scores[key] = score
                    except ValueError:
                        continue
        
        # Map scores to database fields
        field_mapping = {
            'viral_potential': 'viral_potential',
            'engagement_trigger': 'engagement_trigger',
            'controversy_level': 'controversy_level',
            'actionability': 'actionability',
            'emotional_impact': 'emotional_impact',
            'career_relevance': 'career_relevance',
            'timeliness': 'timeliness',
            'credibility': 'credibility',
            'uniqueness': 'uniqueness',
            'shareability': 'shareability',
            'comment_worthiness': 'comment_worthiness',
            'dm_trigger': 'dm_trigger'
        }
        
        for key, field in field_mapping.items():
            result[field] = scores.get(key, 5)  # Default to 5 if not found
        
        # Extract other information
        result['target_audience'] = "professionals"  # Default
        result['best_posting_time'] = "morning"  # Default
        result['dm_opportunity_score'] = scores.get('dm_trigger', 5)
        
        # Generate default hooks and post
        result['viral_hooks'] = [
            "What if everything you know about AI is wrong?",
            "This AI breakthrough changes everything.",
            "Unpopular opinion: AI won't replace you, but..."
        ]
        
        result['linkedin_post_draft'] = f"""What if everything you know about AI is wrong?

The latest developments in artificial intelligence are reshaping how we work and think.

Key insight: AI adoption is accelerating faster than predicted.

Key insight: New opportunities are emerging for professionals who adapt.

Key insight: The future of work is being written right now.

Here's my take: Those who embrace AI tools today will lead tomorrow's workforce.

What's your strategy for staying ahead in the AI revolution?

#AI #FutureOfWork #ArtificialIntelligence #CareerGrowth"""
        
        result['engagement_question'] = "What's your strategy for staying ahead in the AI revolution?"
        
        return result
        
    except Exception as e:
        logger.error(f"Error parsing Gemini response: {str(e)}")
        # Return default values
        return {
            'viral_potential': 5,
            'engagement_trigger': 5,
            'controversy_level': 5,
            'actionability': 5,
            'emotional_impact': 5,
            'career_relevance': 5,
            'timeliness': 5,
            'credibility': 5,
            'uniqueness': 5,
            'shareability': 5,
            'comment_worthiness': 5,
            'dm_trigger': 5,
            'target_audience': 'professionals',
            'best_posting_time': 'morning',
            'viral_hooks': ['Default hook 1', 'Default hook 2', 'Default hook 3'],
            'linkedin_post_draft': 'Default LinkedIn post content',
            'engagement_question': 'What are your thoughts on this?'
        }


def calculate_final_score(analysis_data: Dict[str, Any]) -> float:
    """Calculate final composite score based on weighted dimensions"""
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
    
    score = 0.0
    for field, weight in weights.items():
        score += analysis_data.get(field, 5) * weight
    
    return round(score, 2)


def passes_quality_gate(analysis_data: Dict[str, Any], content: RawContent) -> bool:
    """Check if content passes quality gate requirements"""
    # Minimum score requirements
    min_requirements = {
        'viral_potential': 7,
        'dm_trigger': 7,
        'engagement_trigger': 6,
        'career_relevance': 7,
        'actionability': 6
    }
    
    for field, min_score in min_requirements.items():
        if analysis_data.get(field, 0) < min_score:
            return False
    
    # Disqualifiers
    if analysis_data.get('controversy_level', 0) > 9:
        return False
    
    if analysis_data.get('credibility', 0) < 6:
        return False
    
    # Check content age (must be less than 48 hours)
    if content.scraped_at:
        hours_old = (datetime.utcnow() - content.scraped_at).total_seconds() / 3600
        if hours_old > 48:
            return False
    
    # Check content length
    if len(content.content or "") < 100:
        return False
    
    return True


@celery_app.task(bind=True)
def analyze_new_content(self):
    """Analyze new content using Gemini API"""
    db = SessionLocal()
    
    if not settings.google_gemini_api_key:
        log_system_event(db, "ERROR", "ai_analyzer", 
                        "Google Gemini API key not configured")
        db.close()
        return {"status": "error", "message": "No Gemini API key"}
    
    try:
        # Get unanalyzed content from the last 24 hours
        cutoff_time = datetime.utcnow() - timedelta(hours=24)
        
        unanalyzed_content = db.query(RawContent).filter(
            and_(
                RawContent.scraped_at >= cutoff_time,
                ~RawContent.id.in_(
                    db.query(AIAnalysis.content_id)
                )
            )
        ).limit(50).all()  # Process max 50 items per run
        
        if not unanalyzed_content:
            log_system_event(db, "INFO", "ai_analyzer", 
                            "No new content to analyze")
            db.close()
            return {"status": "success", "analyzed_count": 0}
        
        model = genai.GenerativeModel('gemini-2.0-flash-exp')
        analyzed_count = 0
        
        for content in unanalyzed_content:
            try:
                # Create analysis prompt
                prompt = create_analysis_prompt(content)
                
                # Call Gemini API
                response = model.generate_content(prompt)
                
                if response.text:
                    # Parse response
                    analysis_data = parse_gemini_response(response.text)
                    
                    # Calculate final score
                    final_score = calculate_final_score(analysis_data)
                    
                    # Check quality gate
                    passed_quality_gate = passes_quality_gate(analysis_data, content)
                    
                    # Create AI analysis record
                    ai_analysis = AIAnalysis(
                        content_id=content.id,
                        viral_potential=analysis_data.get('viral_potential', 5),
                        engagement_trigger=analysis_data.get('engagement_trigger', 5),
                        controversy_level=analysis_data.get('controversy_level', 5),
                        actionability=analysis_data.get('actionability', 5),
                        emotional_impact=analysis_data.get('emotional_impact', 5),
                        career_relevance=analysis_data.get('career_relevance', 5),
                        timeliness=analysis_data.get('timeliness', 5),
                        credibility=analysis_data.get('credibility', 5),
                        uniqueness=analysis_data.get('uniqueness', 5),
                        shareability=analysis_data.get('shareability', 5),
                        comment_worthiness=analysis_data.get('comment_worthiness', 5),
                        dm_trigger=analysis_data.get('dm_trigger', 5),
                        final_score=final_score,
                        viral_hooks=analysis_data.get('viral_hooks', []),
                        linkedin_post_draft=analysis_data.get('linkedin_post_draft', ''),
                        engagement_question=analysis_data.get('engagement_question', ''),
                        target_audience=analysis_data.get('target_audience', ''),
                        best_posting_time=analysis_data.get('best_posting_time', 'morning'),
                        passed_quality_gate=passed_quality_gate
                    )
                    
                    db.add(ai_analysis)
                    analyzed_count += 1
                    
                    # Update task progress
                    self.update_state(
                        state='PROGRESS',
                        meta={
                            'current': analyzed_count,
                            'total': len(unanalyzed_content),
                            'content_title': content.title[:50]
                        }
                    )
                
            except Exception as e:
                logger.error(f"Error analyzing content {content.id}: {str(e)}")
                log_system_event(db, "ERROR", "ai_analyzer", 
                               f"Failed to analyze content: {content.title[:100]}", 
                               {"error": str(e), "content_id": str(content.id)})
        
        db.commit()
        
        log_system_event(db, "INFO", "ai_analyzer", 
                        f"Successfully analyzed {analyzed_count} content items")
        
        return {"status": "success", "analyzed_count": analyzed_count}
        
    except Exception as e:
        logger.error(f"AI analysis failed: {str(e)}")
        log_system_event(db, "ERROR", "ai_analyzer", 
                        f"AI analysis failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()


@celery_app.task(bind=True)
def analyze_single_content(self, content_id: str):
    """Analyze a single piece of content (for manual triggers)"""
    db = SessionLocal()
    
    try:
        content = db.query(RawContent).filter(RawContent.id == content_id).first()
        
        if not content:
            return {"status": "error", "message": "Content not found"}
        
        # Check if already analyzed
        existing_analysis = db.query(AIAnalysis).filter(
            AIAnalysis.content_id == content_id
        ).first()
        
        if existing_analysis:
            return {"status": "error", "message": "Content already analyzed"}
        
        if not settings.google_gemini_api_key:
            return {"status": "error", "message": "No Gemini API key"}
        
        model = genai.GenerativeModel('gemini-2.0-flash-exp')
        
        # Create analysis prompt
        prompt = create_analysis_prompt(content)
        
        # Call Gemini API
        response = model.generate_content(prompt)
        
        if response.text:
            # Parse response
            analysis_data = parse_gemini_response(response.text)
            
            # Calculate final score
            final_score = calculate_final_score(analysis_data)
            
            # Check quality gate
            passed_quality_gate = passes_quality_gate(analysis_data, content)
            
            # Create AI analysis record
            ai_analysis = AIAnalysis(
                content_id=content.id,
                viral_potential=analysis_data.get('viral_potential', 5),
                engagement_trigger=analysis_data.get('engagement_trigger', 5),
                controversy_level=analysis_data.get('controversy_level', 5),
                actionability=analysis_data.get('actionability', 5),
                emotional_impact=analysis_data.get('emotional_impact', 5),
                career_relevance=analysis_data.get('career_relevance', 5),
                timeliness=analysis_data.get('timeliness', 5),
                credibility=analysis_data.get('credibility', 5),
                uniqueness=analysis_data.get('uniqueness', 5),
                shareability=analysis_data.get('shareability', 5),
                comment_worthiness=analysis_data.get('comment_worthiness', 5),
                dm_trigger=analysis_data.get('dm_trigger', 5),
                final_score=final_score,
                viral_hooks=analysis_data.get('viral_hooks', []),
                linkedin_post_draft=analysis_data.get('linkedin_post_draft', ''),
                engagement_question=analysis_data.get('engagement_question', ''),
                target_audience=analysis_data.get('target_audience', ''),
                best_posting_time=analysis_data.get('best_posting_time', 'morning'),
                passed_quality_gate=passed_quality_gate
            )
            
            db.add(ai_analysis)
            db.commit()
            
            log_system_event(db, "INFO", "ai_analyzer", 
                            f"Successfully analyzed single content: {content.title[:100]}")
            
            return {
                "status": "success", 
                "analysis_id": str(ai_analysis.id),
                "final_score": final_score,
                "passed_quality_gate": passed_quality_gate
            }
        
        return {"status": "error", "message": "No response from Gemini API"}
        
    except Exception as e:
        logger.error(f"Single content analysis failed: {str(e)}")
        log_system_event(db, "ERROR", "ai_analyzer", 
                        f"Single content analysis failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()