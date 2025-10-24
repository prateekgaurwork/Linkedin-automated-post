# LinkedIn Content Automation System

A comprehensive AI-powered LinkedIn content automation platform that transforms professionals into thought leaders through intelligent content curation, generation, and engagement.

## 🎯 System Overview

This system operates 24/7 to:

* **Scrape content** from Reddit, news sources, Twitter, and Hacker News
* **Analyze content** using Google Gemini 2.0 Flash API with 12-dimension scoring
* **Select optimal content** daily using machine learning algorithms
* **Generate viral LinkedIn posts** with optimized hooks and formatting
* **Auto-post to LinkedIn** at optimal times (11 AM daily)
* **Monitor engagement** and respond to comments intelligently
* **Track performance** and learn from results to improve future selections
* **Detect job opportunities** from comments and engagement

## 🚀 Key Features

### Autonomous Content Pipeline

* **Multi-source aggregation**: Reddit (10 subreddits), news APIs, Twitter, Hacker News
* **AI-powered analysis**: 12-dimensional scoring (viral potential, engagement trigger, controversy level, etc.)
* **Quality gates**: Automatic filtering based on minimum thresholds
* **Duplicate prevention**: URL and content similarity checking

### Intelligent Posting System

* **Daily selection**: Autonomous choice of best content using learning algorithms
* **Viral post generation**: LinkedIn-optimized formatting with hooks
* **Scheduled posting**: Automatic publishing at 11 AM daily
* **Hook rotation**: A/B testing different hook styles for optimization

### Performance Tracking & Learning

* **Real-time metrics**: Impressions, engagement rate, comments, shares
* **Learning algorithms**: Continuous improvement based on performance data
* **Prediction accuracy**: Analysis of AI predictions vs actual results
* **Optimization insights**: Actionable recommendations for improvement

### Engagement Automation

* **Comment monitoring**: Real-time detection of new comments
* **AI responses**: Contextual replies using Gemini API
* **Opportunity detection**: Automatic flagging of job inquiries
* **Rate limiting**: Respectful automation within LinkedIn’s guidelines

## 🏗️ Technical Architecture

### Backend Stack

* **FastAPI**: High-performance Python web framework
* **PostgreSQL**: Primary database for all data storage
* **Redis**: Caching and Celery job queue broker
* **Celery**: Distributed task queue for scheduled jobs
* **SQLAlchemy**: ORM with async support

### AI & APIs

* **Google Gemini 2.0 Flash**: Content analysis and response generation
* **LinkedIn API v2**: Post publishing and engagement monitoring
* **Reddit API**: Content scraping from subreddits
* **News APIs**: RSS feeds and NewsAPI.org integration
* **Twitter API v2**: Optional social media content source

### Database Schema

8 core tables with comprehensive relationships:

* `raw_content`: Scraped articles with metadata
* `ai_analysis`: Gemini API outputs with 12-dimension scores
* `selected_posts`: Daily post selections with reasoning
* `posted_history`: Published LinkedIn posts tracking
* `performance_metrics`: Time-series engagement data
* `learning_insights`: ML algorithm learnings and weight adjustments
* `opportunities`: Job inquiry detection and management
* `system_logs`: Error tracking and system events

## 🛠️ Installation & Setup

### Prerequisites

* Python 3.11+
* PostgreSQL 15+
* Redis 7+
* Docker & Docker Compose (recommended)

### Quick Start with Docker

1.  **Clone the repository**
    ```bash
    git clone <repository-url>
    cd linkedin-content-automation
    ```
2.  **Configure environment variables**
    ```bash
    cp .env.example .env
    # Edit .env with your API keys and credentials
    ```
3.  **Start the system**
    ```bash
    docker-compose up -d
    ```
4.  **Initialize the database**
    ```bash
    docker-compose exec backend alembic upgrade head
    ```
5.  **Access the system**
    * **API Documentation**: `http://localhost:8000/docs`
    * **Celery Monitoring**: `http://localhost:5555`
    * **Frontend Dashboard**: `http://localhost:3000`

### Manual Installation

1.  **Install dependencies**
    ```bash
    pip install -r requirements.txt
    ```
2.  **Set up PostgreSQL and Redis**
    ```bash
    # PostgreSQL
    createdb linkedin_automation
    # Redis (start service)
    redis-server
    ```
3.  **Configure environment**
    ```bash
    export DATABASE_URL="postgresql://user:pass@localhost:5432/linkedin_automation"
    export REDIS_URL="redis://localhost:6379/0"
    # Add other environment variables from .env.example
    ```
4.  **Run database migrations**
    ```bash
    alembic upgrade head
    ```
5.  **Start services**
    ```bash
    # Terminal 1: FastAPI server
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

    # Terminal 2: Celery worker
    celery -A app.celery_app worker --loglevel=info

    # Terminal 3: Celery beat (scheduler)
    celery -A app.celery_app beat --loglevel=info

    # Terminal 4: Celery flower (monitoring)
    celery -A app.celery_app flower --port=5555
    ```

## 🔧 Configuration

### Required API Keys

Add these to your `.env` file:

```ini
# Google Gemini API (Required)
GOOGLE_GEMINI_API_KEY=your_gemini_api_key_here

# LinkedIn API (Required)
LINKEDIN_CLIENT_ID=your_linkedin_client_id
LINKEDIN_CLIENT_SECRET=your_linkedin_client_secret
LINKEDIN_ACCESS_TOKEN=your_linkedin_access_token
LINKEDIN_USER_ID=your_linkedin_user_id

# Reddit API (Required)
REDDIT_CLIENT_ID=your_reddit_client_id
REDDIT_CLIENT_SECRET=your_reddit_client_secret

# Optional APIs
TWITTER_BEARER_TOKEN=your_twitter_bearer_token
NEWSAPI_KEY=your_newsapi_key

### LinkedIn API Setup

1.  Create a LinkedIn App at `https://developer.linkedin.com/`
2.  Request access to **LinkedIn Marketing Developer Platform**
3.  Generate OAuth 2.0 credentials
4.  Obtain user access token with required scopes:
    * `w_member_social` (post content)
    * `r_liteprofile` (read profile)

### Content Sources Configuration

The system scrapes from these sources by default:

* **Reddit**: r/artificial, r/MachineLearning, r/Futurology, r/ChatGPT, r/OpenAI, r/singularity, r/cscareerquestions, r/Entrepreneur, r/startups, r/technology
* **News**: TechCrunch AI, VentureBeat AI, The Verge AI, MIT Technology Review, Wired AI, Ars Technica
* **Twitter**: AI-related hashtags and trending topics
* **Hacker News**: Top stories filtered for AI/tech content

## 📊 Dashboard Features

### Overview Page

* Today’s selected post preview
* Countdown to posting time
* Performance metrics summary
* System health indicators

### Content Pipeline

* Real-time content analysis feed
* Top candidates for tomorrow
* Content source statistics
* Quality gate pass rates

### Performance Analytics

* Engagement trends over time
* Best/worst performing posts
* Hook performance comparison
* Optimal posting time analysis

### Opportunities Management

* Job inquiry alerts
* Connection request notifications
* Opportunity response templates
* Networking insights

### Learning Insights

* AI-generated recommendations
* Audience preference analysis
* Content optimization suggestions
* Prediction accuracy metrics

### Manual Override

* Force select different posts
* Edit generated content
* Pause/resume automation
* Emergency stop controls

## 🎯 Success Metrics

### Target Performance (Within 30 Days)

* **10K+ impressions** per post average
* **3%+ engagement rate** consistently
* **10+ job inquiries** per month via DM
* **500+ new profile views** per month
* **100+ quality connections** per month

### System Performance

* **99%+ posting consistency** (max 3 missed posts/year)
* **80%+ quality gate pass rate** for analyzed content
* **<2 hour response time** for comment replies
* **Sub-second API response times** for dashboard

## 🔒 Safety & Compliance

### Content Moderation

* Multi-layer filtering for inappropriate content
* Fact-checking and source verification
* Misinformation pattern detection
* Human override capabilities

### Rate Limiting

* **Max 1 post per day** (LinkedIn compliance)
* **Max 20 comment replies per day**
* **Max 5 connection requests per day**
* Respectful API usage patterns

### Error Handling

* Comprehensive logging and monitoring
* Automatic retry mechanisms
* Graceful degradation on failures
* Emergency stop functionality

## 📈 Performance Optimization

### Learning Algorithms

The system continuously improves through:

* **Hook performance analysis**: A/B testing different hook styles
* **Content type optimization**: Learning which sources perform best
* **Timing optimization**: Finding optimal posting times
* **Audience insights**: Understanding engagement patterns

### Prediction Accuracy

* Real-time comparison of AI predictions vs actual performance
* Continuous model refinement based on results
* Confidence scoring for content selection
* Feedback loops for algorithm improvement

## 🛡️ Troubleshooting

### Common Issues

* **No content being scraped**
    * Check API credentials in `.env`
    * Verify Reddit/Twitter API access
    * Check system logs: `GET /api/system/logs`
* **LinkedIn posting failures**
    * Verify LinkedIn API credentials
    * Check access token expiration
    * Test connection: `POST /api/tasks/test/linkedin-connection`
* **Low engagement rates**
    * Review content quality gates
    * Analyze hook performance
    * Check posting time optimization
    * Monitor learning insights
* **Database connection errors**
    * Verify PostgreSQL is running
    * Check `DATABASE_URL` configuration
    * Run health check: `GET /health`

### Monitoring & Alerts

* **System health**: `GET /api/system/health`
* **Performance metrics**: `GET /api/analytics/dashboard`
* **Error logs**: `GET /api/system/logs?level=ERROR`
* **Task status**: Celery Flower at `http://localhost:5555`

## 🤝 Contributing

1.  Fork the repository
2.  Create a feature branch
3.  Make your changes
4.  Add tests for new functionality
5.  Submit a pull request

### Development Setup

```bash
# Install development dependencies
pip install -r requirements.txt

# Run tests
pytest

# Code formatting
black app/
isort app/

# Type checking
mypy app/

## 📄 License

This project is licensed under the MIT License - see the `LICENSE` file for details.

## 🆘 Support

For support and questions:

* Check the documentation at `/docs`
* Review system logs for errors
* Monitor Celery tasks in Flower
* Use the manual override features for immediate control

## 🔮 Future Enhancements

* Multi-platform support (Twitter, Instagram)
* Advanced personalization based on industry
* Team collaboration features
* Enterprise-grade analytics
* Mobile app for monitoring
* Integration with CRM systems