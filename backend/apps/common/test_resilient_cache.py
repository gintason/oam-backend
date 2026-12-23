"""Redis full/down must never break requests; one shared pool per process."""
from django.test import SimpleTestCase, TestCase

from apps.common.cache import ResilientRedisCache

OPTS = {"OPTIONS": {"pool_class": "redis.BlockingConnectionPool", "max_connections": 5, "timeout": 0.2,
                    "socket_connect_timeout": 0.2, "socket_timeout": 0.2}}


class ResilientCacheTests(TestCase):
    def test_falls_back_to_memory_when_redis_is_unreachable(self):
        c = ResilientRedisCache("redis://127.0.0.1:6399/0", OPTS)       # nothing listens here
        c.set("k", 41, 30)
        self.assertEqual(c.get("k"), 41)
        self.assertTrue(c.add("n", 1, 30))
        self.assertEqual(c.incr("n"), 2)
        c.delete("k")
        self.assertIsNone(c.get("k"))

    def test_instances_share_one_capped_pool(self):
        a = ResilientRedisCache("redis://127.0.0.1:6398/0", OPTS)
        b = ResilientRedisCache("redis://127.0.0.1:6398/0", OPTS)
        pa = a._cache._get_connection_pool(write=True)
        pb = b._cache._get_connection_pool(write=True)
        self.assertIs(pa, pb)
        self.assertEqual(pa.max_connections, 5)

    def test_login_rate_limit_still_works_without_redis(self):
        from django.test import override_settings
        from rest_framework.test import APIClient
        caches = {"default": {"BACKEND": "apps.common.cache.ResilientRedisCache",
                              "LOCATION": "redis://127.0.0.1:6399/0", **OPTS}}
        with override_settings(CACHES=caches, SECURE_SSL_REDIRECT=False):
            from django.core.cache import caches as cache_handler
            cache_handler._settings = None
            r = APIClient().post("/api/v1/auth/login/", {"identifier": "nobody@example.com", "password": "x"},
                                 format="json")
            self.assertLess(r.status_code, 500, r.content)
