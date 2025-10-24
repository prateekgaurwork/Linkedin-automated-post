import asyncio
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Any
import praw
import tweepy
import httpx
import feedparser
from bs4 import BeautifulSoup
from celery import current_task
from sqlalchemy.orm import Session

from ..celery_app import celery_app
from ..database import SessionLocal
from ..models import RawContent, SystemLog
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


@celery_app.task(bind=True)
def scrape_reddit_content(self):
    """Scrape content from specified Reddit subreddits"""
    db = SessionLocal()
    try:
        # Initialize Reddit API
        reddit = praw.Reddit(
            client_id=settings.reddit_client_id,
            client_secret=settings.reddit_client_secret,
            user_agent=settings.reddit_user_agent
        )
        
        subreddits = [
            "artificial", "MachineLearning", "Futurology", "ChatGPT", 
            "OpenAI", "singularity", "cscareerquestions", "Entrepreneur", 
            "startups", "technology"
        ]
        
        scraped_count = 0
        
        for subreddit_name in subreddits:
            try:
                subreddit = reddit.subreddit(subreddit_name)
                
                # Get hot posts from the last 24 hours
                for submission in subreddit.hot(limit=20):
                    # Skip if already exists
                    existing = db.query(RawContent).filter(
                        RawContent.url == submission.url
                    ).first()
                    
                    if existing:
                        continue
                    
                    # Create content entry
                    content = RawContent(
                        source=f"reddit_{subreddit_name}",
                        title=submission.title,
                        content=submission.selftext[:2000] if submission.selftext else "",
                        url=submission.url,
                        author=str(submission.author) if submission.author else "unknown",
                        published_at=datetime.fromtimestamp(submission.created_utc),
                        engagement_score=submission.score,
                        comments_count=submission.num_comments,
                        shares_count=0,  # Reddit doesn't have shares
                        raw_data={
                            "upvote_ratio": submission.upvote_ratio,
                            "awards": submission.total_awards_received,
                            "subreddit": subreddit_name,
                            "permalink": submission.permalink
                        }
                    )
                    
                    db.add(content)
                    scraped_count += 1
                
                # Update task progress
                current_task.update_state(
                    state='PROGRESS',
                    meta={'current': subreddits.index(subreddit_name) + 1, 'total': len(subreddits)}
                )
                
            except Exception as e:
                logger.error(f"Error scraping subreddit {subreddit_name}: {str(e)}")
                log_system_event(db, "ERROR", "reddit_scraper", 
                               f"Failed to scrape r/{subreddit_name}", {"error": str(e)})
        
        db.commit()
        
        log_system_event(db, "INFO", "reddit_scraper", 
                        f"Successfully scraped {scraped_count} posts from Reddit")
        
        return {"status": "success", "scraped_count": scraped_count}
        
    except Exception as e:
        logger.error(f"Reddit scraping failed: {str(e)}")
        log_system_event(db, "ERROR", "reddit_scraper", 
                        f"Reddit scraping failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()


@celery_app.task(bind=True)
def scrape_news_content(self):
    """Scrape content from news sources and RSS feeds"""
    db = SessionLocal()
    try:
        scraped_count = 0
        
        # RSS feeds to scrape
        rss_feeds = {
            "techcrunch_ai": "https://techcrunch.com/category/artificial-intelligence/feed/",
            "venturebeat_ai": "https://venturebeat.com/ai/feed/",
            "theverge_ai": "https://www.theverge.com/ai-artificial-intelligence/rss/index.xml",
            "mit_tech_review": "https://www.technologyreview.com/feed/",
            "wired_ai": "https://www.wired.com/feed/tag/ai/latest/rss",
            "ars_technica": "https://feeds.arstechnica.com/arstechnica/technology-lab"
        }
        
        for source_name, feed_url in rss_feeds.items():
            try:
                feed = feedparser.parse(feed_url)
                
                for entry in feed.entries[:10]:  # Limit to 10 entries per feed
                    # Skip if already exists
                    existing = db.query(RawContent).filter(
                        RawContent.url == entry.link
                    ).first()
                    
                    if existing:
                        continue
                    
                    # Parse published date
                    published_at = None
                    if hasattr(entry, 'published_parsed') and entry.published_parsed:
                        published_at = datetime(*entry.published_parsed[:6])
                    
                    # Extract content
                    content_text = ""
                    if hasattr(entry, 'summary'):
                        content_text = BeautifulSoup(entry.summary, 'html.parser').get_text()[:2000]
                    elif hasattr(entry, 'description'):
                        content_text = BeautifulSoup(entry.description, 'html.parser').get_text()[:2000]
                    
                    content = RawContent(
                        source=source_name,
                        title=entry.title,
                        content=content_text,
                        url=entry.link,
                        author=entry.get('author', 'Unknown'),
                        published_at=published_at,
                        engagement_score=0,  # RSS feeds don't have engagement metrics
                        comments_count=0,
                        shares_count=0,
                        raw_data={
                            "tags": [tag.term for tag in entry.get('tags', [])],
                            "feed_source": source_name
                        }
                    )
                    
                    db.add(content)
                    scraped_count += 1
                
            except Exception as e:
                logger.error(f"Error scraping RSS feed {source_name}: {str(e)}")
                log_system_event(db, "ERROR", "news_scraper", 
                               f"Failed to scrape {source_name}", {"error": str(e)})
        
        # NewsAPI integration for Google News
        if settings.newsapi_key:
            try:
                async with httpx.AsyncClient() as client:
                    # Search for AI-related news
                    queries = [
                        "artificial intelligence business",
                        "AI job market",
                        "future of work automation"
                    ]
                    
                    for query in queries:
                        response = await client.get(
                            "https://newsapi.org/v2/everything",
                            params={
                                "q": query,
                                "language": "en",
                                "sortBy": "publishedAt",
                                "pageSize": 10,
                                "apiKey": settings.newsapi_key
                            }
                        )
                        
                        if response.status_code == 200:
                            data = response.json()
                            
                            for article in data.get("articles", []):
                                # Skip if already exists
                                existing = db.query(RawContent).filter(
                                    RawContent.url == article["url"]
                                ).first()
                                
                                if existing:
                                    continue
                                
                                published_at = None
                                if article.get("publishedAt"):
                                    published_at = datetime.fromisoformat(
                                        article["publishedAt"].replace("Z", "+00:00")
                                    )
                                
                                content = RawContent(
                                    source="google_news",
                                    title=article["title"],
                                    content=article.get("description", "")[:2000],
                                    url=article["url"],
                                    author=article.get("author", "Unknown"),
                                    published_at=published_at,
                                    engagement_score=0,
                                    comments_count=0,
                                    shares_count=0,
                                    raw_data={
                                        "source_name": article.get("source", {}).get("name"),
                                        "query": query
                                    }
                                )
                                
                                db.add(content)
                                scraped_count += 1
                        
            except Exception as e:
                logger.error(f"Error scraping Google News: {str(e)}")
                log_system_event(db, "ERROR", "news_scraper", 
                               f"Failed to scrape Google News", {"error": str(e)})
        
        db.commit()
        
        log_system_event(db, "INFO", "news_scraper", 
                        f"Successfully scraped {scraped_count} articles from news sources")
        
        return {"status": "success", "scraped_count": scraped_count}
        
    except Exception as e:
        logger.error(f"News scraping failed: {str(e)}")
        log_system_event(db, "ERROR", "news_scraper", 
                        f"News scraping failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()


@celery_app.task(bind=True)
def scrape_twitter_content(self):
    """Scrape content from Twitter/X"""
    db = SessionLocal()
    
    if not settings.twitter_bearer_token:
        log_system_event(db, "WARNING", "twitter_scraper", 
                        "Twitter Bearer Token not configured, skipping Twitter scraping")
        db.close()
        return {"status": "skipped", "message": "No Twitter API credentials"}
    
    try:
        # Initialize Twitter API v2
        client = tweepy.Client(bearer_token=settings.twitter_bearer_token)
        
        scraped_count = 0
        
        # Search queries for AI-related content
        queries = [
            "#AI #ArtificialIntelligence",
            "#FutureOfWork",
            "#MachineLearning",
            "#ChatGPT",
            "#OpenAI"
        ]
        
        for query in queries:
            try:
                tweets = client.search_recent_tweets(
                    query=query,
                    max_results=20,
                    tweet_fields=["created_at", "author_id", "public_metrics", "context_annotations"]
                )
                
                if tweets.data:
                    for tweet in tweets.data:
                        # Skip if already exists
                        tweet_url = f"https://twitter.com/user/status/{tweet.id}"
                        existing = db.query(RawContent).filter(
                            RawContent.url == tweet_url
                        ).first()
                        
                        if existing:
                            continue
                        
                        metrics = tweet.public_metrics
                        
                        content = RawContent(
                            source="twitter",
                            title=tweet.text[:100] + "..." if len(tweet.text) > 100 else tweet.text,
                            content=tweet.text,
                            url=tweet_url,
                            author=f"user_{tweet.author_id}",
                            published_at=tweet.created_at,
                            engagement_score=metrics.get("like_count", 0),
                            comments_count=metrics.get("reply_count", 0),
                            shares_count=metrics.get("retweet_count", 0),
                            raw_data={
                                "tweet_id": tweet.id,
                                "retweet_count": metrics.get("retweet_count", 0),
                                "quote_count": metrics.get("quote_count", 0),
                                "query": query,
                                "context_annotations": tweet.context_annotations
                            }
                        )
                        
                        db.add(content)
                        scraped_count += 1
                        
            except Exception as e:
                logger.error(f"Error scraping Twitter query '{query}': {str(e)}")
                log_system_event(db, "ERROR", "twitter_scraper", 
                               f"Failed to scrape Twitter query: {query}", {"error": str(e)})
        
        db.commit()
        
        log_system_event(db, "INFO", "twitter_scraper", 
                        f"Successfully scraped {scraped_count} tweets from Twitter")
        
        return {"status": "success", "scraped_count": scraped_count}
        
    except Exception as e:
        logger.error(f"Twitter scraping failed: {str(e)}")
        log_system_event(db, "ERROR", "twitter_scraper", 
                        f"Twitter scraping failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()


@celery_app.task(bind=True)
def scrape_hackernews_content(self):
    """Scrape content from Hacker News"""
    db = SessionLocal()
    try:
        scraped_count = 0
        
        async with httpx.AsyncClient() as client:
            # Get top stories
            response = await client.get("https://hacker-news.firebaseio.com/v0/topstories.json")
            
            if response.status_code == 200:
                story_ids = response.json()[:30]  # Get top 30 stories
                
                for story_id in story_ids:
                    try:
                        # Get story details
                        story_response = await client.get(
                            f"https://hacker-news.firebaseio.com/v0/item/{story_id}.json"
                        )
                        
                        if story_response.status_code == 200:
                            story = story_response.json()
                            
                            # Skip if not a story or already exists
                            if story.get("type") != "story" or not story.get("url"):
                                continue
                            
                            existing = db.query(RawContent).filter(
                                RawContent.url == story["url"]
                            ).first()
                            
                            if existing:
                                continue
                            
                            # Filter for AI/tech related content
                            title_lower = story.get("title", "").lower()
                            if not any(keyword in title_lower for keyword in [
                                "ai", "artificial intelligence", "machine learning", 
                                "automation", "tech", "startup", "programming"
                            ]):
                                continue
                            
                            published_at = None
                            if story.get("time"):
                                published_at = datetime.fromtimestamp(story["time"])
                            
                            content = RawContent(
                                source="hackernews",
                                title=story.get("title", ""),
                                content=story.get("text", "")[:2000] if story.get("text") else "",
                                url=story["url"],
                                author=story.get("by", "unknown"),
                                published_at=published_at,
                                engagement_score=story.get("score", 0),
                                comments_count=story.get("descendants", 0),
                                shares_count=0,
                                raw_data={
                                    "hn_id": story_id,
                                    "hn_url": f"https://news.ycombinator.com/item?id={story_id}"
                                }
                            )
                            
                            db.add(content)
                            scraped_count += 1
                            
                    except Exception as e:
                        logger.error(f"Error processing HN story {story_id}: {str(e)}")
        
        db.commit()
        
        log_system_event(db, "INFO", "hackernews_scraper", 
                        f"Successfully scraped {scraped_count} stories from Hacker News")
        
        return {"status": "success", "scraped_count": scraped_count}
        
    except Exception as e:
        logger.error(f"Hacker News scraping failed: {str(e)}")
        log_system_event(db, "ERROR", "hackernews_scraper", 
                        f"Hacker News scraping failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()