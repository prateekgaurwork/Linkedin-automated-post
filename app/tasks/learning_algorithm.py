import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import and_, desc, func
import numpy as np
from sklearn.linear_model import LinearRegression

from ..celery_app import celery_app
from ..database import SessionLocal
from ..models import (
    PostedHistory, PerformanceMetrics, AIAnalysis, 
    LearningInsight, SystemLog, SelectedPost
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


def get_performance_data(db: Session, days_back: int = 30) -> List[Dict[str, Any]]:
    """Get performance data for learning analysis"""
    cutoff_date = datetime.utcnow() - timedelta(days=days_back)
    
    # Query for posts with their final performance metrics
    performance_query = db.query(
        PostedHistory,
        AIAnalysis,
        PerformanceMetrics
    ).join(
        SelectedPost, PostedHistory.selected_post_id == SelectedPost.id
    ).join(
        AIAnalysis, SelectedPost.analysis_id == AIAnalysis.id
    ).join(
        PerformanceMetrics, PostedHistory.id == PerformanceMetrics.posted_history_id
    ).filter(
        PostedHistory.posted_at >= cutoff_date
    ).all()
    
    # Group by post and get final metrics
    post_performance = {}
    
    for post, analysis, metrics in performance_query:
        post_id = post.id
        
        if post_id not in post_performance:
            post_performance[post_id] = {
                'post': post,
                'analysis': analysis,
                'final_metrics': metrics,
                'max_impressions': metrics.impressions,
                'max_engagement_rate': metrics.engagement_rate
            }
        else:
            # Keep the metrics with highest impressions (latest/final)
            if metrics.impressions > post_performance[post_id]['max_impressions']:
                post_performance[post_id]['final_metrics'] = metrics
                post_performance[post_id]['max_impressions'] = metrics.impressions
                post_performance[post_id]['max_engagement_rate'] = metrics.engagement_rate
    
    return list(post_performance.values())


def analyze_hook_performance(performance_data: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Analyze which hook types perform best"""
    hook_performance = {}
    
    for data in performance_data:
        hook_variation = data['post'].hook_variation or 0
        engagement_rate = float(data['final_metrics'].engagement_rate or 0)
        impressions = data['final_metrics'].impressions or 0
        
        if hook_variation not in hook_performance:
            hook_performance[hook_variation] = {
                'total_posts': 0,
                'total_engagement': 0,
                'total_impressions': 0,
                'avg_engagement_rate': 0,
                'avg_impressions': 0
            }
        
        hook_performance[hook_variation]['total_posts'] += 1
        hook_performance[hook_variation]['total_engagement'] += engagement_rate
        hook_performance[hook_variation]['total_impressions'] += impressions
    
    # Calculate averages
    for hook_type, stats in hook_performance.items():
        if stats['total_posts'] > 0:
            stats['avg_engagement_rate'] = stats['total_engagement'] / stats['total_posts']
            stats['avg_impressions'] = stats['total_impressions'] / stats['total_posts']
    
    return hook_performance


def analyze_content_type_performance(performance_data: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Analyze which content types perform best"""
    content_performance = {}
    
    for data in performance_data:
        source = data['analysis'].content.source
        engagement_rate = float(data['final_metrics'].engagement_rate or 0)
        impressions = data['final_metrics'].impressions or 0
        
        if source not in content_performance:
            content_performance[source] = {
                'total_posts': 0,
                'total_engagement': 0,
                'total_impressions': 0,
                'avg_engagement_rate': 0,
                'avg_impressions': 0
            }
        
        content_performance[source]['total_posts'] += 1
        content_performance[source]['total_engagement'] += engagement_rate
        content_performance[source]['total_impressions'] += impressions
    
    # Calculate averages
    for source, stats in content_performance.items():
        if stats['total_posts'] > 0:
            stats['avg_engagement_rate'] = stats['total_engagement'] / stats['total_posts']
            stats['avg_impressions'] = stats['total_impressions'] / stats['total_posts']
    
    return content_performance


def analyze_posting_time_performance(performance_data: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Analyze optimal posting times"""
    time_performance = {}
    
    for data in performance_data:
        posting_hour = data['post'].posted_at.hour if data['post'].posted_at else 11
        engagement_rate = float(data['final_metrics'].engagement_rate or 0)
        impressions = data['final_metrics'].impressions or 0
        
        if posting_hour not in time_performance:
            time_performance[posting_hour] = {
                'total_posts': 0,
                'total_engagement': 0,
                'total_impressions': 0,
                'avg_engagement_rate': 0,
                'avg_impressions': 0
            }
        
        time_performance[posting_hour]['total_posts'] += 1
        time_performance[posting_hour]['total_engagement'] += engagement_rate
        time_performance[posting_hour]['total_impressions'] += impressions
    
    # Calculate averages
    for hour, stats in time_performance.items():
        if stats['total_posts'] > 0:
            stats['avg_engagement_rate'] = stats['total_engagement'] / stats['total_posts']
            stats['avg_impressions'] = stats['total_impressions'] / stats['total_posts']
    
    return time_performance


def generate_learning_insights(
    hook_performance: Dict[str, Any],
    content_performance: Dict[str, Any],
    time_performance: Dict[str, Any],
    performance_data: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Generate actionable learning insights"""
    insights = []
    
    # Hook performance insights
    if hook_performance:
        best_hook = max(hook_performance.items(), key=lambda x: x[1]['avg_engagement_rate'])
        worst_hook = min(hook_performance.items(), key=lambda x: x[1]['avg_engagement_rate'])
        
        if best_hook[1]['avg_engagement_rate'] > worst_hook[1]['avg_engagement_rate'] * 1.2:
            insights.append({
                'type': 'hook_performance',
                'description': f"Hook type {best_hook[0]} performs {best_hook[1]['avg_engagement_rate']:.1f}% better than hook type {worst_hook[0]}",
                'confidence': 80,
                'weight_adjustment': 0.15,
                'based_on_posts': sum(stats['total_posts'] for stats in hook_performance.values())
            })
    
    # Content type insights
    if content_performance:
        best_source = max(content_performance.items(), key=lambda x: x[1]['avg_engagement_rate'])
        
        if best_source[1]['avg_engagement_rate'] > 2.0:
            insights.append({
                'type': 'content_source',
                'description': f"Content from {best_source[0]} consistently achieves {best_source[1]['avg_engagement_rate']:.1f}% engagement rate",
                'confidence': 75,
                'weight_adjustment': 0.10,
                'based_on_posts': best_source[1]['total_posts']
            })
    
    # Posting time insights
    if time_performance:
        best_time = max(time_performance.items(), key=lambda x: x[1]['avg_engagement_rate'])
        
        if best_time[1]['total_posts'] >= 3:
            insights.append({
                'type': 'posting_time',
                'description': f"Posts at {best_time[0]}:00 achieve {best_time[1]['avg_engagement_rate']:.1f}% average engagement",
                'confidence': 70,
                'weight_adjustment': 0.05,
                'based_on_posts': best_time[1]['total_posts']
            })
    
    # Performance trend insights
    if len(performance_data) >= 5:
        recent_performance = [float(data['final_metrics'].engagement_rate or 0) for data in performance_data[-5:]]
        older_performance = [float(data['final_metrics'].engagement_rate or 0) for data in performance_data[:-5]]
        
        if older_performance and recent_performance:
            recent_avg = np.mean(recent_performance)
            older_avg = np.mean(older_performance)
            
            if recent_avg > older_avg * 1.1:
                insights.append({
                    'type': 'performance_trend',
                    'description': f"Performance improving: recent posts average {recent_avg:.1f}% vs {older_avg:.1f}% previously",
                    'confidence': 85,
                    'weight_adjustment': 0.05,
                    'based_on_posts': len(performance_data)
                })
    
    return insights


@celery_app.task(bind=True)
def run_learning_algorithm(self):
    """Run the learning algorithm to update content selection weights"""
    db = SessionLocal()
    
    try:
        # Get performance data for analysis
        performance_data = get_performance_data(db, days_back=30)
        
        if len(performance_data) < 5:
            log_system_event(db, "INFO", "learning_algorithm", 
                            "Insufficient data for learning algorithm (need at least 5 posts)")
            db.close()
            return {"status": "insufficient_data", "posts_analyzed": len(performance_data)}
        
        # Analyze different performance aspects
        hook_performance = analyze_hook_performance(performance_data)
        content_performance = analyze_content_type_performance(performance_data)
        time_performance = analyze_posting_time_performance(performance_data)
        
        # Generate learning insights
        insights = generate_learning_insights(
            hook_performance, content_performance, time_performance, performance_data
        )
        
        # Deactivate old insights
        db.query(LearningInsight).filter(LearningInsight.active == True).update(
            {"active": False}
        )
        
        # Save new insights
        insights_created = 0
        for insight_data in insights:
            learning_insight = LearningInsight(
                insight_type=insight_data['type'],
                insight_description=insight_data['description'],
                confidence_score=insight_data['confidence'],
                based_on_posts=insight_data['based_on_posts'],
                weight_adjustment=insight_data['weight_adjustment'],
                active=True
            )
            
            db.add(learning_insight)
            insights_created += 1
        
        db.commit()
        
        # Log learning results
        log_system_event(db, "INFO", "learning_algorithm", 
                        f"Learning algorithm completed: analyzed {len(performance_data)} posts, "
                        f"generated {insights_created} insights")
        
        return {
            "status": "success",
            "posts_analyzed": len(performance_data),
            "insights_generated": insights_created,
            "hook_performance": hook_performance,
            "content_performance": content_performance,
            "time_performance": time_performance
        }
        
    except Exception as e:
        logger.error(f"Learning algorithm failed: {str(e)}")
        log_system_event(db, "ERROR", "learning_algorithm", 
                        f"Learning algorithm failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()


@celery_app.task(bind=True)
def analyze_prediction_accuracy(self):
    """Analyze how accurate our AI predictions are"""
    db = SessionLocal()
    
    try:
        # Get posts with both predictions and actual performance
        performance_query = db.query(
            PostedHistory,
            AIAnalysis,
            PerformanceMetrics
        ).join(
            SelectedPost, PostedHistory.selected_post_id == SelectedPost.id
        ).join(
            AIAnalysis, SelectedPost.analysis_id == AIAnalysis.id
        ).join(
            PerformanceMetrics, PostedHistory.id == PerformanceMetrics.posted_history_id
        ).filter(
            PostedHistory.predicted_performance.isnot(None)
        ).all()
        
        if len(performance_query) < 3:
            return {"status": "insufficient_data"}
        
        prediction_accuracy = {
            'total_posts': len(performance_query),
            'viral_potential_accuracy': 0,
            'engagement_accuracy': 0,
            'dm_trigger_accuracy': 0,
            'overall_accuracy': 0
        }
        
        viral_predictions = []
        engagement_predictions = []
        dm_predictions = []
        
        for post, analysis, metrics in performance_query:
            predicted = post.predicted_performance
            actual_engagement = float(metrics.engagement_rate or 0)
            
            # Analyze viral potential accuracy
            predicted_viral = predicted.get('viral_potential', 5)
            actual_viral = 10 if metrics.impressions >= 10000 else 5 if metrics.impressions >= 5000 else 2
            viral_predictions.append(abs(predicted_viral - actual_viral))
            
            # Analyze engagement accuracy
            predicted_engagement = predicted.get('engagement_trigger', 5)
            actual_engagement_score = 10 if actual_engagement >= 3.0 else 5 if actual_engagement >= 1.5 else 2
            engagement_predictions.append(abs(predicted_engagement - actual_engagement_score))
            
            # Analyze DM trigger accuracy (simplified)
            predicted_dm = predicted.get('dm_trigger', 5)
            # This would need actual DM data, for now use engagement as proxy
            actual_dm_score = 8 if actual_engagement >= 2.5 else 5
            dm_predictions.append(abs(predicted_dm - actual_dm_score))
        
        # Calculate accuracy scores
        if viral_predictions:
            prediction_accuracy['viral_potential_accuracy'] = max(0, 100 - (np.mean(viral_predictions) * 10))
        if engagement_predictions:
            prediction_accuracy['engagement_accuracy'] = max(0, 100 - (np.mean(engagement_predictions) * 10))
        if dm_predictions:
            prediction_accuracy['dm_trigger_accuracy'] = max(0, 100 - (np.mean(dm_predictions) * 10))
        
        prediction_accuracy['overall_accuracy'] = np.mean([
            prediction_accuracy['viral_potential_accuracy'],
            prediction_accuracy['engagement_accuracy'],
            prediction_accuracy['dm_trigger_accuracy']
        ])
        
        # Create insight about prediction accuracy
        if prediction_accuracy['overall_accuracy'] >= 70:
            confidence_level = "high"
        elif prediction_accuracy['overall_accuracy'] >= 50:
            confidence_level = "medium"
        else:
            confidence_level = "low"
        
        accuracy_insight = LearningInsight(
            insight_type="prediction_accuracy",
            insight_description=f"AI prediction accuracy is {prediction_accuracy['overall_accuracy']:.1f}% ({confidence_level} confidence)",
            confidence_score=int(prediction_accuracy['overall_accuracy']),
            based_on_posts=len(performance_query),
            weight_adjustment=0.0,
            active=True
        )
        
        db.add(accuracy_insight)
        db.commit()
        
        log_system_event(db, "INFO", "learning_algorithm", 
                        f"Prediction accuracy analysis: {prediction_accuracy['overall_accuracy']:.1f}% overall accuracy")
        
        return {
            "status": "success",
            "prediction_accuracy": prediction_accuracy
        }
        
    except Exception as e:
        logger.error(f"Prediction accuracy analysis failed: {str(e)}")
        log_system_event(db, "ERROR", "learning_algorithm", 
                        f"Prediction accuracy analysis failed: {str(e)}")
        return {"status": "error", "message": str(e)}
    finally:
        db.close()