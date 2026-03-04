"""
Notification Routes
====================
REST API for candidate in-app notifications.
"""

from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from bson import ObjectId
import logging

from backend.models.database import get_db
from backend.services.notification_service import notification_service

logger = logging.getLogger(__name__)
bp = Blueprint('notifications', __name__, url_prefix='/api/notifications')


@bp.route('', methods=['GET'])
@jwt_required()
def get_notifications():
    """Get notifications for the current user."""
    try:
        current_user = get_jwt_identity()
        user_id = current_user if isinstance(current_user, str) else current_user.get('user_id')

        unread_only = request.args.get('unread_only', 'false').lower() == 'true'
        limit = min(int(request.args.get('limit', 50)), 200)

        notifications = notification_service.get_user_notifications(
            user_id=user_id,
            unread_only=unread_only,
            limit=limit,
        )
        unread_count = notification_service.get_unread_count(user_id)

        return jsonify({
            'notifications': notifications,
            'unread_count': unread_count,
            'total': len(notifications),
        }), 200

    except Exception as e:
        logger.error(f"Error fetching notifications: {e}")
        return jsonify({'error': str(e)}), 500


@bp.route('/<notification_id>/read', methods=['PUT'])
@jwt_required()
def mark_read(notification_id):
    """Mark a single notification as read."""
    try:
        current_user = get_jwt_identity()
        user_id = current_user if isinstance(current_user, str) else current_user.get('user_id')

        success = notification_service.mark_as_read(notification_id, user_id)
        if success:
            return jsonify({'message': 'Marked as read'}), 200
        return jsonify({'error': 'Notification not found'}), 404

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/read-all', methods=['PUT'])
@jwt_required()
def mark_all_read():
    """Mark all notifications as read for the current user."""
    try:
        current_user = get_jwt_identity()
        user_id = current_user if isinstance(current_user, str) else current_user.get('user_id')

        count = notification_service.mark_all_read(user_id)
        return jsonify({'message': f'{count} notifications marked as read'}), 200

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/unread-count', methods=['GET'])
@jwt_required()
def unread_count():
    """Get just the unread count (lightweight poll endpoint)."""
    try:
        current_user = get_jwt_identity()
        user_id = current_user if isinstance(current_user, str) else current_user.get('user_id')

        count = notification_service.get_unread_count(user_id)
        return jsonify({'unread_count': count}), 200

    except Exception as e:
        return jsonify({'error': str(e)}), 500
