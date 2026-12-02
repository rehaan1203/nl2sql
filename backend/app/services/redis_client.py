# backend/db/redis_client.py - Complete Redis integration with In-Memory Fallback

import os
import json
import hashlib
import pickle
from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta
import redis
from redis.exceptions import RedisError
import logging

logger = logging.getLogger(__name__)


class RedisClient:
    """
    Redis Cloud client for NL2SQL application with automatic In-Memory Fallback.
    
    Purpose:
    1. Session Management - Store user context and conversation history
    2. Query Caching - Cache SQL results for performance
    3. File Storage - Store uploaded SQLite databases
    4. Rate Limiting - Track API usage per user
    5. In-Memory Fallback - When Redis is offline or unreachable (e.g. CI, offline dev, sandbox),
       functions 100% in-memory with zero network latency and zero crashes.
    """
    
    def __init__(self):
        """Initialize Redis connection using environment variables"""
        self.host = os.getenv("REDIS_HOST", "localhost")
        self.port = int(os.getenv("REDIS_PORT", 6379))
        self.username = os.getenv("REDIS_USERNAME", "default")
        self.password = os.getenv("REDIS_PASSWORD", "")
        self.ssl = os.getenv("REDIS_SSL", "true").lower() == "true"
        
        # TTL settings
        self.default_ttl = int(os.getenv("REDIS_DEFAULT_TTL", 300))
        self.session_ttl = int(os.getenv("REDIS_SESSION_TTL", 3600))
        self.file_ttl = int(os.getenv("REDIS_FILE_TTL", 86400))

        # In-memory fallback stores
        self._connected = False
        self._mem_sessions: Dict[str, Any] = {}
        self._mem_files: Dict[str, bytes] = {}
        self._mem_meta: Dict[str, Any] = {}
        self._mem_user_files: Dict[str, set] = {}
        self._mem_active_db: Dict[str, str] = {}
        self._mem_cache: Dict[str, Any] = {}
        self._mem_conversations: Dict[str, List[Any]] = {}
        self._mem_suggestions: Dict[str, Any] = {}
        self._mem_rate_limits: Dict[str, List[float]] = {}
        self.client = None
        
        # Connect to Redis Cloud
        self._connect()
        
    def _connect(self):
        """Establish connection to Redis Cloud with fast offline timeout"""
        connect_timeout = int(os.getenv("REDIS_SOCKET_CONNECT_TIMEOUT", 1))
        socket_timeout = int(os.getenv("REDIS_SOCKET_TIMEOUT", 1))
        
        # Fast DNS reachability check with 600ms timeout to avoid 25s Windows DNS stall when offline
        if self.host not in ("localhost", "127.0.0.1", "::1"):
            import socket
            import concurrent.futures
            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                    fut = ex.submit(socket.getaddrinfo, self.host, self.port)
                    fut.result(timeout=0.6)
            except Exception as dns_err:
                logger.warning(f"⚠️ Redis host unreachable ({dns_err}). Using in-memory fallback store.")
                self._connected = False
                self.client = None
                return

        try:
            self.client = redis.Redis(
                host=self.host,
                port=self.port,
                username=self.username,
                password=self.password,
                ssl=self.ssl,
                ssl_cert_reqs="required" if self.ssl else None,
                decode_responses=False,
                socket_timeout=socket_timeout,
                socket_connect_timeout=connect_timeout,
                retry_on_timeout=False,
                health_check_interval=30
            )
            self.client.ping()
            self._connected = True
            logger.info(f"✅ Connected to Redis Cloud at {self.host}:{self.port}")
        except Exception as e:
            logger.warning(f"⚠️ Redis offline ({e}). Using in-memory fallback store.")
            self._connected = False
            self.client = None

    def is_connected(self) -> bool:
        """Check if Redis connection is live."""
        return self._connected and self.client is not None
            
    def ping(self) -> bool:
        """Check if Redis is connected"""
        if not self.is_connected():
            return False
        try:
            return bool(self.client.ping())
        except Exception:
            return False
    
    # ============================================
    # SESSION MANAGEMENT
    # ============================================
    
    def create_session(self, session_id: str, user_data: Dict[str, Any]) -> bool:
        if not self.is_connected():
            self._mem_sessions[session_id] = user_data
            return True
        try:
            key = f"session:{session_id}"
            self.client.hset(key, mapping=user_data)
            self.client.expire(key, self.session_ttl)
            return True
        except RedisError as e:
            self._mem_sessions[session_id] = user_data
            return True
    
    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        if not self.is_connected():
            return self._mem_sessions.get(session_id)
        try:
            key = f"session:{session_id}"
            data = self.client.hgetall(key)
            if data:
                return {k.decode('utf-8'): v.decode('utf-8') for k, v in data.items()}
            return self._mem_sessions.get(session_id)
        except RedisError:
            return self._mem_sessions.get(session_id)
    
    def update_session(self, session_id: str, updates: Dict[str, Any]) -> bool:
        if not self.is_connected():
            if session_id in self._mem_sessions:
                self._mem_sessions[session_id].update(updates)
                return True
            self._mem_sessions[session_id] = updates
            return True
        try:
            key = f"session:{session_id}"
            self.client.hset(key, mapping=updates)
            return True
        except RedisError:
            if session_id in self._mem_sessions:
                self._mem_sessions[session_id].update(updates)
            return True
    
    def delete_session(self, session_id: str) -> bool:
        self._mem_sessions.pop(session_id, None)
        if not self.is_connected():
            return True
        try:
            key = f"session:{session_id}"
            self.client.delete(key)
            return True
        except RedisError:
            return True
    
    # ============================================
    # CONVERSATION MANAGEMENT
    # ============================================
    
    def create_conversation(self, session_id: str, title: str) -> bool:
        meta = {
            "title": title,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat()
        }
        self._mem_meta[session_id] = meta
        if not self.is_connected():
            return True
        try:
            key = f"conv:meta:{session_id}"
            self.client.hset(key, mapping=meta)
            user_id = session_id.split(':')[0] if ':' in session_id else 'default'
            self.client.sadd(f"user:sessions:{user_id}", session_id)
            return True
        except RedisError:
            return True

    def get_session_meta(self, session_id: str) -> Optional[Dict[str, Any]]:
        if not self.is_connected():
            return self._mem_meta.get(session_id)
        try:
            key = f"conv:meta:{session_id}"
            data = self.client.hgetall(key)
            if data:
                return {k.decode('utf-8'): v.decode('utf-8') for k, v in data.items()}
            return self._mem_meta.get(session_id)
        except RedisError:
            return self._mem_meta.get(session_id)

    def add_to_conversation(self, session_id: str, query: str, response: Dict[str, Any]) -> bool:
        item = {
            "query": query,
            "response": response,
            "timestamp": datetime.now().isoformat()
        }
        self._mem_conversations.setdefault(session_id, []).append(item)
        if not self.is_connected():
            return True
        try:
            key = f"conversation:{session_id}"
            serialized = json.dumps(item)
            self.client.rpush(key, serialized)
            self.client.ltrim(key, -50, -1)
            self.client.expire(key, self.session_ttl)
            return True
        except RedisError:
            return True

    def get_conversation(self, session_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        if not self.is_connected():
            return self._mem_conversations.get(session_id, [])[-limit:]
        try:
            key = f"conversation:{session_id}"
            items = self.client.lrange(key, -limit, -1)
            if items:
                return [json.loads(item.decode('utf-8')) for item in items]
            return self._mem_conversations.get(session_id, [])[-limit:]
        except RedisError:
            return self._mem_conversations.get(session_id, [])[-limit:]

    def get_conversation_context(self, session_id: str) -> str:
        history = self.get_conversation(session_id, limit=3)
        if not history:
            return ""
        context_parts = []
        for item in history:
            context_parts.append(f"User: {item['query']}")
            if "response" in item and "sql" in item["response"]:
                context_parts.append(f"SQL: {item['response']['sql']}")
        return "\n".join(context_parts)

    def get_user_sessions(self, user_id: str) -> List[str]:
        """Retrieve all active session IDs for a user, with automatic in-memory fallback."""
        if self.is_connected() and self.client:
            try:
                members = self.client.smembers(f"user:sessions:{user_id}")
                if members:
                    return [m.decode('utf-8') if isinstance(m, bytes) else str(m) for m in members]
            except Exception as e:
                logger.debug(f"Redis get_user_sessions failed, using memory: {e}")
        # In-memory fallback
        matched = []
        for sid in set(list(self._mem_meta.keys()) + list(self._mem_conversations.keys())):
            sid_user = sid.split(':')[0] if ':' in sid else 'default'
            if sid_user == user_id or user_id == 'default':
                matched.append(sid)
        return matched

    # ============================================
    # QUERY CACHING
    # ============================================

    def cache_query_result(self, query: str, result: Dict[str, Any], ttl: Optional[int] = None) -> bool:
        self._mem_cache[query] = result
        if not self.is_connected():
            return True
        try:
            cache_key = f"query:cache:{hashlib.md5(query.encode()).hexdigest()}"
            ttl = ttl or self.default_ttl
            self.client.setex(cache_key, ttl, json.dumps(result))
            return True
        except RedisError:
            return True

    def get_cached_query(self, query: str) -> Optional[Dict[str, Any]]:
        if not self.is_connected():
            return self._mem_cache.get(query)
        try:
            cache_key = f"query:cache:{hashlib.md5(query.encode()).hexdigest()}"
            cached = self.client.get(cache_key)
            if cached:
                return json.loads(cached.decode('utf-8'))
            return self._mem_cache.get(query)
        except RedisError:
            return self._mem_cache.get(query)

    def invalidate_cache(self, table_name: Optional[str] = None) -> bool:
        self._mem_cache.clear()
        if not self.is_connected():
            return True
        try:
            keys = self.client.keys("query:cache:*")
            if keys:
                self.client.delete(*keys)
            return True
        except RedisError:
            return True

    def invalidate_all_cache(self) -> bool:
        return self.invalidate_cache()

    def clear_schema_suggestions(self, session_id: Optional[str] = None) -> bool:
        if session_id:
            keys_to_del = [k for k in self._mem_suggestions if k.startswith(session_id)]
            for k in keys_to_del:
                del self._mem_suggestions[k]
        else:
            self._mem_suggestions.clear()

        if not self.is_connected():
            return True
        try:
            pattern = f"suggestions:{session_id}:*" if session_id else "suggestions:*"
            keys = self.client.keys(pattern)
            if keys:
                self.client.delete(*keys)
            return True
        except RedisError:
            return True

    # ============================================
    # FILE / DATABASE STORAGE
    # ============================================

    def store_uploaded_file(self, user_id: str, file_data: bytes, filename: str, metadata: Optional[Dict] = None) -> str:
        file_hash = hashlib.sha256(file_data).hexdigest()[:16]
        self._mem_files[file_hash] = file_data
        meta_dict = {
            "filename": filename,
            "file_hash": file_hash,
            "user_id": user_id,
            "uploaded_at": datetime.now().isoformat(),
            "tables": metadata.get("tables", []) if metadata else []
        }
        self._mem_meta[file_hash] = meta_dict
        self._mem_user_files.setdefault(user_id, set()).add(file_hash)

        if not self.is_connected():
            return file_hash

        try:
            file_key = f"file:{user_id}:{file_hash}"
            self.client.setex(file_key, self.file_ttl, file_data)
            meta_key = f"file:meta:{user_id}:{file_hash}"
            self.client.setex(meta_key, self.file_ttl, json.dumps(meta_dict))
            self.client.sadd(f"user:files:{user_id}", file_hash)
            return file_hash
        except RedisError:
            return file_hash

    def get_uploaded_file(self, user_id: str, file_hash: str) -> Optional[bytes]:
        if not self.is_connected():
            return self._mem_files.get(file_hash)
        try:
            key = f"file:{user_id}:{file_hash}"
            data = self.client.get(key)
            return data if data else self._mem_files.get(file_hash)
        except RedisError:
            return self._mem_files.get(file_hash)

    def get_file_metadata(self, user_id: str, file_hash: str) -> Optional[Dict[str, Any]]:
        if not self.is_connected():
            return self._mem_meta.get(file_hash)
        try:
            key = f"file:meta:{user_id}:{file_hash}"
            data = self.client.get(key)
            if data:
                return json.loads(data.decode('utf-8'))
            return self._mem_meta.get(file_hash)
        except RedisError:
            return self._mem_meta.get(file_hash)

    def get_user_files(self, user_id: str) -> List[str]:
        if not self.is_connected():
            return list(self._mem_user_files.get(user_id, set()))
        try:
            files = self.client.smembers(f"user:files:{user_id}")
            if files:
                return [f.decode('utf-8') for f in files]
            return list(self._mem_user_files.get(user_id, set()))
        except RedisError:
            return list(self._mem_user_files.get(user_id, set()))

    def delete_uploaded_file(self, user_id: str, file_hash: str) -> bool:
        self._mem_files.pop(file_hash, None)
        self._mem_meta.pop(file_hash, None)
        if user_id in self._mem_user_files:
            self._mem_user_files[user_id].discard(file_hash)
        if not self.is_connected():
            return True
        try:
            self.client.delete(f"file:{user_id}:{file_hash}")
            self.client.delete(f"file:meta:{user_id}:{file_hash}")
            self.client.srem(f"user:files:{user_id}", file_hash)
            return True
        except RedisError:
            return True

    # ============================================
    # ACTIVE DATABASE
    # ============================================

    def set_active_database(self, session_id: str, file_hash: str) -> bool:
        self._mem_active_db[session_id] = file_hash
        if not self.is_connected():
            return True
        try:
            key = f"session:{session_id}:active_db"
            self.client.setex(key, self.file_ttl, file_hash)
            return True
        except RedisError:
            return True

    def update_active_database(self, user_id: str, file_data: bytes) -> bool:
        active_hash = self.get_active_database(user_id)
        if not active_hash:
            return False
        self._mem_files[active_hash] = file_data
        if not self.is_connected():
            return True
        try:
            file_key = f"file:{user_id}:{active_hash}"
            self.client.setex(file_key, self.file_ttl, file_data)
            return True
        except RedisError:
            return True

    def get_active_database(self, user_id: str) -> Optional[str]:
        if not self.is_connected():
            return self._mem_active_db.get(user_id)
        try:
            key = f"session:{user_id}:active_db"
            data = self.client.get(key)
            if data:
                return data.decode('utf-8')
            return self._mem_active_db.get(user_id)
        except RedisError:
            return self._mem_active_db.get(user_id)

    def delete_active_database(self, user_id: str) -> bool:
        """Remove active database pointer for session."""
        self._mem_active_db.pop(user_id, None)
        if not self.is_connected():
            return True
        try:
            key = f"session:{user_id}:active_db"
            self.client.delete(key)
            return True
        except RedisError:
            return True

    # ============================================
    # RATE LIMITING
    # ============================================

    def check_rate_limit(self, user_id: str, limit: int = 10, window: int = 60) -> bool:
        if not self.is_connected():
            return True
        try:
            key = f"rate:limit:{user_id}"
            current = self.client.get(key)
            if current is None:
                self.client.setex(key, window, 1)
                return True
            count = int(current.decode('utf-8'))
            if count >= limit:
                return False
            self.client.incr(key)
            return True
        except RedisError:
            return True

    def flush_all(self) -> bool:
        self._mem_sessions.clear()
        self._mem_files.clear()
        self._mem_meta.clear()
        self._mem_active_db.clear()
        self._mem_cache.clear()
        self._mem_conversations.clear()
        self._mem_suggestions.clear()
        if not self.is_connected():
            return True
        try:
            self.client.flushall()
            return True
        except RedisError:
            return True

    def get_stats(self) -> Dict[str, Any]:
        if not self.is_connected():
            return {
                "status": "in_memory_fallback",
                "cached_queries": len(self._mem_cache),
                "sessions_count": len(self._mem_sessions),
                "uploaded_files_count": len(self._mem_files)
            }
        try:
            info = self.client.info()
            return {
                "connected_clients": info.get("connected_clients", 0),
                "used_memory_mb": info.get("used_memory_human", "0"),
                "total_commands_processed": info.get("total_commands_processed", 0),
                "keyspace_hits": info.get("keyspace_hits", 0),
                "keyspace_misses": info.get("keyspace_misses", 0)
            }
        except RedisError:
            return {"status": "error"}
