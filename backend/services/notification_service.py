"""
Candidate Notification Service
================================
Sends real-time notifications to candidates when:
- Application status changes (shortlisted, interviewed, hired, rejected)
- Assessment is assigned
- Interview is scheduled
- Assessment results are ready

Notifications are stored in MongoDB and retrieved by the frontend.
Email notifications are sent via the existing email_service.
"""

import logging
from datetime import datetime
from bson import ObjectId
from typing import Optional, List, Dict, Any

logger = logging.getLogger(__name__)


class NotificationService:
    """Manages in-app notifications for candidates."""

    TYPES = {
        'status_change': '📋',
        'assessment_assigned': '📝',
        'interview_scheduled': '🎤',
        'assessment_results': '📊',
        'application_received': '✅',
        'welcome': '👋',
        'system': 'ℹ️',
    }

    def __init__(self, db=None):
        self._db = db

    @property
    def db(self):
        if self._db is None:
            from backend.models.database import get_db
            self._db = get_db()
        return self._db

    @property
    def collection(self):
        return self.db['notifications']

    def create_notification(
        self,
        user_id: str,
        notification_type: str,
        title: str,
        message: str,
        data: Optional[Dict[str, Any]] = None,
        send_email: bool = True,
    ) -> Optional[str]:
        """
        Create a new notification for a user.

        Args:
            user_id: Target user's ObjectId string
            notification_type: One of TYPES keys
            title: Short notification title
            message: Notification body
            data: Extra metadata (job_id, application_id, etc.)
            send_email: Whether to also send an email

        Returns:
            Notification ObjectId string, or None on failure
        """
        try:
            doc = {
                'user_id': user_id,
                'type': notification_type,
                'icon': self.TYPES.get(notification_type, 'ℹ️'),
                'title': title,
                'message': message,
                'data': data or {},
                'read': False,
                'created_at': datetime.utcnow(),
            }
            result = self.collection.insert_one(doc)
            notification_id = str(result.inserted_id)

            logger.info(f"🔔 Notification created [{notification_type}] for user {user_id}: {title}")

            # Attempt email delivery
            if send_email:
                self._send_email_notification(user_id, title, message, notification_type)

            return notification_id

        except Exception as e:
            logger.error(f"Failed to create notification: {e}")
            return None

    def get_user_notifications(
        self,
        user_id: str,
        unread_only: bool = False,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Get notifications for a user, newest first."""
        query = {'user_id': user_id}
        if unread_only:
            query['read'] = False

        notifications = list(
            self.collection
            .find(query)
            .sort('created_at', -1)
            .limit(limit)
        )
        for n in notifications:
            n['_id'] = str(n['_id'])
            if hasattr(n.get('created_at'), 'isoformat'):
                n['created_at'] = n['created_at'].isoformat()
        return notifications

    def get_unread_count(self, user_id: str) -> int:
        """Get count of unread notifications."""
        return self.collection.count_documents({
            'user_id': user_id,
            'read': False,
        })

    def mark_as_read(self, notification_id: str, user_id: str) -> bool:
        """Mark a single notification as read."""
        result = self.collection.update_one(
            {'_id': ObjectId(notification_id), 'user_id': user_id},
            {'$set': {'read': True, 'read_at': datetime.utcnow()}}
        )
        return result.modified_count > 0

    def mark_all_read(self, user_id: str) -> int:
        """Mark all notifications as read for a user."""
        result = self.collection.update_many(
            {'user_id': user_id, 'read': False},
            {'$set': {'read': True, 'read_at': datetime.utcnow()}}
        )
        return result.modified_count

    # ── Convenience methods for common events ──

    def notify_status_change(
        self,
        candidate_id: str,
        job_title: str,
        old_status: str,
        new_status: str,
        job_id: str = '',
        application_id: str = '',
    ):
        """Notify candidate that their application status changed."""
        status_messages = {
            'shortlisted': f'Great news! Your application for "{job_title}" has been shortlisted.',
            'interviewed': f'You have been moved to the interview stage for "{job_title}".',
            'hired': f'🎉 Congratulations! You have been hired for "{job_title}"!',
            'rejected': f'We appreciate your interest in "{job_title}". Unfortunately, we have decided to move forward with other candidates.',
            'pending': f'Your application for "{job_title}" is under review.',
        }
        message = status_messages.get(
            new_status,
            f'Your application status for "{job_title}" has been updated to {new_status}.'
        )
        title = f'Application Update: {new_status.capitalize()}'

        return self.create_notification(
            user_id=candidate_id,
            notification_type='status_change',
            title=title,
            message=message,
            data={
                'job_id': job_id,
                'application_id': application_id,
                'old_status': old_status,
                'new_status': new_status,
            },
        )

    def notify_assessment_assigned(
        self,
        candidate_id: str,
        assessment_title: str,
        job_title: str = '',
        session_id: str = '',
    ):
        """Notify candidate that an assessment has been assigned."""
        return self.create_notification(
            user_id=candidate_id,
            notification_type='assessment_assigned',
            title='New Assessment Assigned',
            message=f'You have a new assessment: "{assessment_title}"{" for " + job_title if job_title else ""}. Complete it before the deadline.',
            data={'session_id': session_id, 'assessment_title': assessment_title},
        )

    def notify_assessment_results(
        self,
        candidate_id: str,
        assessment_title: str,
        score: float,
        passed: bool,
        session_id: str = '',
    ):
        """Notify candidate that their assessment results are ready."""
        verdict = 'Passed ✅' if passed else 'Did not pass'
        return self.create_notification(
            user_id=candidate_id,
            notification_type='assessment_results',
            title='Assessment Results Ready',
            message=f'Your results for "{assessment_title}" are ready. Score: {score:.0f}% — {verdict}',
            data={'session_id': session_id, 'score': score, 'passed': passed},
        )

    def notify_interview_scheduled(
        self,
        candidate_id: str,
        job_title: str,
        interview_time: str = '',
        interview_id: str = '',
    ):
        """Notify candidate about a scheduled interview."""
        time_str = f' on {interview_time}' if interview_time else ''
        return self.create_notification(
            user_id=candidate_id,
            notification_type='interview_scheduled',
            title='Interview Scheduled',
            message=f'An interview has been scheduled for "{job_title}"{time_str}.',
            data={'interview_id': interview_id, 'job_title': job_title},
        )

    def _send_email_notification(
        self,
        user_id: str,
        title: str,
        message: str,
        notification_type: str,
    ):
        """Best-effort email delivery for notifications."""
        try:
            user = self.db['users'].find_one({'_id': ObjectId(user_id)})
            if not user or not user.get('email'):
                return

            # Check user email preferences
            prefs = self.db.get('email_preferences', {})
            user_prefs = None
            if prefs:
                user_prefs = prefs.find_one({'user_id': user_id})
            if user_prefs and not user_prefs.get('notifications_enabled', True):
                return

            from backend.utils.email_service import email_service
            email_service.send_email(
                to_email=user['email'],
                subject=f'Smart Hiring — {title}',
                html_content=f"""
                <div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;padding:20px;">
                    <div style="background:linear-gradient(135deg,#667eea,#764ba2);padding:20px;border-radius:12px 12px 0 0;">
                        <h2 style="color:white;margin:0;">🔔 {title}</h2>
                    </div>
                    <div style="background:#f8fafc;padding:20px;border-radius:0 0 12px 12px;border:1px solid #e2e8f0;">
                        <p style="color:#334155;font-size:16px;line-height:1.6;">{message}</p>
                        <a href="{self._get_frontend_url()}" 
                           style="display:inline-block;margin-top:16px;padding:10px 24px;background:#4f46e5;color:white;text-decoration:none;border-radius:8px;font-weight:600;">
                            View in Portal →
                        </a>
                    </div>
                </div>
                """,
                text_content=f"{title}\n\n{message}",
            )
            logger.info(f"📧 Email notification sent to user {user_id}")
        except Exception as e:
            logger.warning(f"Email notification delivery failed: {e}")

    @staticmethod
    def _get_frontend_url() -> str:
        import os
        return os.getenv('FRONTEND_URL', 'http://localhost:5000')


# Singleton instance
notification_service = NotificationService()
