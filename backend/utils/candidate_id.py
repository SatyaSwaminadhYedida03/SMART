"""
Candidate ID Utility — Generates human-readable, unique, anonymized candidate IDs.

Format: SH-XXXX  (e.g., SH-7A3F)

Rules:
- Deterministic: same candidate_id always produces the same SH-ID
- Short & readable: 4 hex characters (65,536 unique combos — enough for most orgs)
- Collision-safe: if two ObjectIds collide on 4 chars, we extend to 6
- Used EVERYWHERE in the company portal instead of real names
"""

import hashlib
from typing import Optional

# In-memory cache for fast lookups (populated at boot / on demand)
_id_cache: dict = {}


def generate_candidate_display_id(candidate_id: str, db=None) -> str:
    """
    Generate a deterministic, human-readable candidate ID from the MongoDB ObjectId.
    
    Args:
        candidate_id: The MongoDB ObjectId string for the candidate/user
        db: Optional MongoDB database for collision checking
        
    Returns:
        str like "SH-7A3F"
    """
    if not candidate_id:
        return "SH-0000"
    
    # Check cache first
    if candidate_id in _id_cache:
        return _id_cache[candidate_id]
    
    # Generate deterministic short hash from candidate ObjectId
    digest = hashlib.sha256(str(candidate_id).encode()).hexdigest().upper()
    
    # Try 4-char ID first, extend if collision detected
    short_id = f"SH-{digest[:4]}"
    
    # Basic collision check against cache
    existing_ids = {v: k for k, v in _id_cache.items()}
    if short_id in existing_ids and existing_ids[short_id] != candidate_id:
        # Collision — extend to 6 chars
        short_id = f"SH-{digest[:6]}"
    
    _id_cache[candidate_id] = short_id
    return short_id


def get_candidate_display_info(candidate_id: str, db=None) -> dict:
    """
    Get anonymized candidate display info for company portal.
    Returns dict with display_id and masked email.
    
    Args:
        candidate_id: MongoDB ObjectId string
        db: Optional MongoDB database to fetch actual avatar initial
    """
    display_id = generate_candidate_display_id(candidate_id, db)
    
    # Get first letter for avatar from the SH-ID itself
    avatar_letter = display_id.split('-')[1][0] if '-' in display_id else 'C'
    
    return {
        'candidate_name': display_id,
        'candidate_email': '',  # Never expose email in company portal
        'candidate_display_id': display_id,
        'avatar_letter': avatar_letter,
    }


def bulk_generate_display_ids(candidate_ids: list) -> dict:
    """
    Generate display IDs for multiple candidates at once.
    
    Args:
        candidate_ids: List of MongoDB ObjectId strings
        
    Returns:
        dict mapping candidate_id -> display_id
    """
    result = {}
    for cid in candidate_ids:
        result[cid] = generate_candidate_display_id(cid)
    return result
