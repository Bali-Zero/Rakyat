"""Count SQL calls made through the query methods of a connection.
Keep fetch-only observations available to existing tests."""


class CountingConnection:
    def __init__(self, conn):
        self.conn = conn
        self.queries = []
        self.fetches = []

    def __getattr__(self, name):
        return getattr(self.conn, name)

    async def fetch(self, sql, *args, **kwargs):
        self.queries.append(("fetch", sql))
        self.fetches.append(sql)
        return await self.conn.fetch(sql, *args, **kwargs)

    async def fetchrow(self, sql, *args, **kwargs):
        self.queries.append(("fetchrow", sql))
        return await self.conn.fetchrow(sql, *args, **kwargs)

    async def fetchval(self, sql, *args, **kwargs):
        self.queries.append(("fetchval", sql))
        return await self.conn.fetchval(sql, *args, **kwargs)

    async def execute(self, sql, *args, **kwargs):
        self.queries.append(("execute", sql))
        return await self.conn.execute(sql, *args, **kwargs)

    async def executemany(self, sql, *args, **kwargs):
        self.queries.append(("executemany", sql))
        return await self.conn.executemany(sql, *args, **kwargs)
