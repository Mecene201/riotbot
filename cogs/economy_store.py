import asyncio
import sqlite3
from pathlib import Path
from typing import Optional


class EconomyStore:
    """SQLite-backed balance store with default starting cash."""

    def __init__(self, path: str = "data/economy.db", starting_cash: int = 500):
        self.path = Path(path)
        self.starting_cash = starting_cash
        self._lock = asyncio.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS balances (
                    user_id TEXT PRIMARY KEY,
                    balance INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS daily_claims (
                    user_id TEXT PRIMARY KEY,
                    last_claim_ts INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS inventories (
                    user_id TEXT NOT NULL,
                    item TEXT NOT NULL,
                    quantity INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (user_id, item)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS defenses (
                    user_id TEXT NOT NULL,
                    defense TEXT NOT NULL,
                    active_until INTEGER NOT NULL DEFAULT 0,
                    cooldown_until INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (user_id, defense)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS powerups (
                    user_id TEXT NOT NULL,
                    pkey TEXT NOT NULL,
                    ready INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (user_id, pkey)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS economy_channels (
                    guild_id TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS marriages (
                    user_id TEXT PRIMARY KEY,
                    partner_id TEXT NOT NULL,
                    marriage_id TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS shared_balances (
                    marriage_id TEXT PRIMARY KEY,
                    balance INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bank_balances (
                    user_id TEXT PRIMARY KEY,
                    balance INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS shared_bank_balances (
                    marriage_id TEXT PRIMARY KEY,
                    balance INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bank_deposit_cooldowns (
                    owner_key TEXT PRIMARY KEY,
                    last_deposit_ts INTEGER NOT NULL
                )
                """
            )
            conn.commit()

    async def _get_raw_balance(self, user_id: int) -> Optional[int]:
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute("SELECT balance FROM balances WHERE user_id = ?", (str(user_id),))
                row = cur.fetchone()
                return row["balance"] if row else None

    async def _marriage_record(self, user_id: int) -> Optional[tuple[str, str]]:
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "SELECT partner_id, marriage_id FROM marriages WHERE user_id = ?", (str(user_id),)
                )
                row = cur.fetchone()
                if row:
                    return row["partner_id"], row["marriage_id"]
                return None

    def _owner_key(self, user_id: int, marriage_id: Optional[str]) -> str:
        return f"m:{marriage_id}" if marriage_id else f"u:{user_id}"

    async def _get_raw_bank(self, user_id: int) -> Optional[int]:
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute("SELECT balance FROM bank_balances WHERE user_id = ?", (str(user_id),))
                row = cur.fetchone()
                return row["balance"] if row else None

    async def ensure_account(self, user_id: int) -> int:
        existing = await self._get_raw_balance(user_id)
        if existing is not None:
            return existing
        async with self._lock:
            with self._connect() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO balances (user_id, balance) VALUES (?, ?)",
                    (str(user_id), self.starting_cash),
                )
                conn.commit()
                return self.starting_cash

    async def get_balance(self, user_id: int) -> int:
        marriage = await self._marriage_record(user_id)
        if marriage:
            _, mid = marriage
            async with self._lock:
                with self._connect() as conn:
                    cur = conn.execute("SELECT balance FROM shared_balances WHERE marriage_id = ?", (mid,))
                    row = cur.fetchone()
                    if row:
                        return row["balance"]
        bal = await self._get_raw_balance(user_id)
        if bal is None:
            return await self.ensure_account(user_id)
        return bal

    async def get_bank_balance(self, user_id: int) -> int:
        marriage = await self._marriage_record(user_id)
        owner_key = self._owner_key(user_id, marriage[1] if marriage else None)
        if marriage:
            _, mid = marriage
            async with self._lock:
                with self._connect() as conn:
                    cur = conn.execute("SELECT balance FROM shared_bank_balances WHERE marriage_id = ?", (mid,))
                    row = cur.fetchone()
                    if row:
                        return row["balance"]
                    # initialize shared bank to 0 if missing
                    conn.execute(
                        "INSERT INTO shared_bank_balances (marriage_id, balance) VALUES (?, 0) ON CONFLICT(marriage_id) DO NOTHING",
                        (mid,),
                    )
                    conn.execute(
                        "INSERT INTO bank_deposit_cooldowns (owner_key, last_deposit_ts) VALUES (?, 0) ON CONFLICT(owner_key) DO NOTHING",
                        (owner_key,),
                    )
                    conn.commit()
                    return 0
        bal = await self._get_raw_bank(user_id)
        if bal is None:
            # initialize to 0
            async with self._lock:
                with self._connect() as conn:
                    conn.execute(
                        "INSERT INTO bank_balances (user_id, balance) VALUES (?, 0) ON CONFLICT(user_id) DO NOTHING",
                        (str(user_id),),
                    )
                    conn.execute(
                        "INSERT INTO bank_deposit_cooldowns (owner_key, last_deposit_ts) VALUES (?, 0) ON CONFLICT(owner_key) DO NOTHING",
                        (owner_key,),
                    )
                    conn.commit()
            return 0
        return bal

    async def change_balance(self, user_id: int, delta: int) -> int:
        marriage = await self._marriage_record(user_id)
        if marriage:
            _, mid = marriage
            async with self._lock:
                with self._connect() as conn:
                    cur = conn.execute("SELECT balance FROM shared_balances WHERE marriage_id = ?", (mid,))
                    row = cur.fetchone()
                    balance = row["balance"] if row else self.starting_cash
                    balance += delta
                    conn.execute(
                        "INSERT INTO shared_balances(marriage_id, balance) VALUES (?, ?) ON CONFLICT(marriage_id) DO UPDATE SET balance = excluded.balance",
                        (mid, balance),
                    )
                    conn.commit()
                    return balance
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute("SELECT balance FROM balances WHERE user_id = ?", (str(user_id),))
                row = cur.fetchone()
                balance = row["balance"] if row else self.starting_cash
                balance += delta
                conn.execute(
                    "INSERT INTO balances(user_id, balance) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = excluded.balance",
                    (str(user_id), balance),
                )
                conn.commit()
                return balance

    async def change_bank_balance(self, user_id: int, delta: int) -> int:
        marriage = await self._marriage_record(user_id)
        owner_key = self._owner_key(user_id, marriage[1] if marriage else None)
        if marriage:
            _, mid = marriage
            async with self._lock:
                with self._connect() as conn:
                    cur = conn.execute("SELECT balance FROM shared_bank_balances WHERE marriage_id = ?", (mid,))
                    row = cur.fetchone()
                    balance = row["balance"] if row else 0
                    balance += delta
                    conn.execute(
                        "INSERT INTO shared_bank_balances(marriage_id, balance) VALUES (?, ?) ON CONFLICT(marriage_id) DO UPDATE SET balance = excluded.balance",
                        (mid, balance),
                    )
                    conn.execute(
                        "INSERT INTO bank_deposit_cooldowns (owner_key, last_deposit_ts) VALUES (?, 0) ON CONFLICT(owner_key) DO NOTHING",
                        (owner_key,),
                    )
                    conn.commit()
                    return balance
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute("SELECT balance FROM bank_balances WHERE user_id = ?", (str(user_id),))
                row = cur.fetchone()
                balance = row["balance"] if row else 0
                balance += delta
                conn.execute(
                    "INSERT INTO bank_balances(user_id, balance) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = excluded.balance",
                    (str(user_id), balance),
                )
                conn.execute(
                    "INSERT INTO bank_deposit_cooldowns (owner_key, last_deposit_ts) VALUES (?, 0) ON CONFLICT(owner_key) DO NOTHING",
                    (owner_key,),
                )
                conn.commit()
                return balance

    async def transfer(self, from_user: int, to_user: int, amount: int) -> None:
        if amount <= 0:
            return
        from_mar = await self._marriage_record(from_user)
        to_mar = await self._marriage_record(to_user)
        if from_mar and to_mar and from_mar[1] == to_mar[1]:
            return  # same shared pool

        async with self._lock:
            with self._connect() as conn:
                # ensure personal rows for non-married users
                for uid, mar in ((from_user, from_mar), (to_user, to_mar)):
                    if mar is None:
                        conn.execute(
                            "INSERT INTO balances(user_id, balance) VALUES (?, ?) ON CONFLICT(user_id) DO NOTHING",
                            (str(uid), self.starting_cash),
                        )

                def _bump_shared(mid: str, delta: int):
                    cur = conn.execute("SELECT balance FROM shared_balances WHERE marriage_id = ?", (mid,))
                    row = cur.fetchone()
                    bal = row["balance"] if row else self.starting_cash
                    bal += delta
                    conn.execute(
                        "INSERT INTO shared_balances(marriage_id, balance) VALUES (?, ?) ON CONFLICT(marriage_id) DO UPDATE SET balance = excluded.balance",
                        (mid, bal),
                    )

                if from_mar:
                    _bump_shared(from_mar[1], -amount)
                else:
                    conn.execute(
                        "UPDATE balances SET balance = balance - ? WHERE user_id = ?",
                        (amount, str(from_user)),
                    )

                if to_mar:
                    _bump_shared(to_mar[1], amount)
                else:
                    conn.execute(
                        "UPDATE balances SET balance = balance + ? WHERE user_id = ?",
                        (amount, str(to_user)),
                    )
                conn.commit()

    async def add_item(self, user_id: int, item: str, qty: int = 1) -> None:
        async with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO inventories (user_id, item, quantity)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id, item)
                    DO UPDATE SET quantity = inventories.quantity + excluded.quantity
                    """,
                    (str(user_id), item, qty),
                )
                conn.commit()

    async def get_inventory(self, user_id: int) -> dict[str, int]:
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "SELECT item, quantity FROM inventories WHERE user_id = ? AND quantity > 0",
                    (str(user_id),),
                )
                return {row["item"]: row["quantity"] for row in cur.fetchall()}

    async def claim_daily(self, user_id: int, amount: int) -> tuple[bool, int]:
        """
        Attempt to claim daily reward. Returns (success, new_balance).
        Enforces a 24h cooldown.
        """
        import time

        now = int(time.time())
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "SELECT last_claim_ts FROM daily_claims WHERE user_id = ?",
                    (str(user_id),),
                )
                row = cur.fetchone()
                if row:
                    last = row["last_claim_ts"]
                    if now - last < 24 * 3600:
                        # check shared balance
                        mar = conn.execute(
                            "SELECT marriage_id FROM marriages WHERE user_id = ?", (str(user_id),)
                        ).fetchone()
                        if mar:
                            sb = conn.execute(
                                "SELECT balance FROM shared_balances WHERE marriage_id = ?", (mar["marriage_id"],)
                            ).fetchone()
                            bal = sb["balance"] if sb else self.starting_cash
                        else:
                            cur_bal = conn.execute(
                                "SELECT balance FROM balances WHERE user_id = ?", (str(user_id),)
                            ).fetchone()
                            bal = cur_bal["balance"] if cur_bal else self.starting_cash
                        return False, bal

                # figure marriage
                mar = conn.execute("SELECT marriage_id FROM marriages WHERE user_id = ?", (str(user_id),)).fetchone()
                if mar:
                    mid = mar["marriage_id"]
                    sb = conn.execute("SELECT balance FROM shared_balances WHERE marriage_id = ?", (mid,)).fetchone()
                    bal = sb["balance"] if sb else self.starting_cash
                    bal += amount
                    conn.execute(
                        "INSERT INTO shared_balances (marriage_id, balance) VALUES (?, ?) ON CONFLICT(marriage_id) DO UPDATE SET balance = excluded.balance",
                        (mid, bal),
                    )
                    new_balance = bal
                else:
                    cur_bal = conn.execute(
                        "SELECT balance FROM balances WHERE user_id = ?", (str(user_id),)
                    ).fetchone()
                    bal = cur_bal["balance"] if cur_bal else self.starting_cash
                    bal += amount
                    conn.execute(
                        "INSERT INTO balances(user_id, balance) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = excluded.balance",
                        (str(user_id), bal),
                    )
                    new_balance = bal

                conn.execute(
                    "INSERT INTO daily_claims(user_id, last_claim_ts) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET last_claim_ts = excluded.last_claim_ts",
                    (str(user_id), now),
                )
                conn.commit()
                return True, new_balance

    async def get_item_quantity(self, user_id: int, item: str) -> int:
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "SELECT quantity FROM inventories WHERE user_id = ? AND item = ?",
                    (str(user_id), item),
                )
                row = cur.fetchone()
                return row["quantity"] if row else 0

    async def consume_item(self, user_id: int, item: str, qty: int = 1) -> bool:
        """Attempt to subtract qty of an item. Returns True if consumed."""
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "SELECT quantity FROM inventories WHERE user_id = ? AND item = ?",
                    (str(user_id), item),
                )
                row = cur.fetchone()
                current = row["quantity"] if row else 0
                if current < qty:
                    return False
                new_qty = current - qty
                conn.execute(
                    """
                    INSERT INTO inventories (user_id, item, quantity)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id, item)
                    DO UPDATE SET quantity = excluded.quantity
                    """,
                    (str(user_id), item, new_qty),
                )
                conn.commit()
                return True

    async def get_defense_state(self, user_id: int, defense: str) -> tuple[int, int]:
        """Return (active_until, cooldown_until) UTC seconds."""
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "SELECT active_until, cooldown_until FROM defenses WHERE user_id = ? AND defense = ?",
                    (str(user_id), defense),
                )
                row = cur.fetchone()
                if not row:
                    return 0, 0
                return row["active_until"], row["cooldown_until"]

    async def set_defense_state(self, user_id: int, defense: str, active_until: int, cooldown_until: int) -> None:
        async with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO defenses (user_id, defense, active_until, cooldown_until)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(user_id, defense)
                    DO UPDATE SET active_until = excluded.active_until, cooldown_until = excluded.cooldown_until
                    """,
                    (str(user_id), defense, active_until, cooldown_until),
                )
                conn.commit()

    async def get_econ_channel(self, guild_id: int) -> Optional[int]:
        if guild_id is None:
            return None
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "SELECT channel_id FROM economy_channels WHERE guild_id = ?",
                    (str(guild_id),),
                )
                row = cur.fetchone()
                return int(row["channel_id"]) if row else None

    async def set_econ_channel(self, guild_id: int, channel_id: int) -> None:
        async with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO economy_channels (guild_id, channel_id)
                    VALUES (?, ?)
                    ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id
                    """,
                    (str(guild_id), str(channel_id)),
                )
                conn.commit()

    async def clear_econ_channel(self, guild_id: int) -> None:
        async with self._lock:
            with self._connect() as conn:
                conn.execute("DELETE FROM economy_channels WHERE guild_id = ?", (str(guild_id),))
                conn.commit()

    # Marriage helpers
    async def get_marriage(self, user_id: int) -> Optional[tuple[int, str]]:
        rec = await self._marriage_record(user_id)
        if rec:
            partner, mid = rec
            return int(partner), mid
        return None

    async def create_marriage(self, user_a: int, user_b: int, combined_balance: int) -> str:
        import uuid

        mid = str(uuid.uuid4())
        # also combine bank balances
        bank_a = await self.get_bank_balance(user_a)
        bank_b = await self.get_bank_balance(user_b)
        combined_bank = bank_a + bank_b
        async with self._lock:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO marriages (user_id, partner_id, marriage_id) VALUES (?, ?, ?)",
                    (str(user_a), str(user_b), mid),
                )
                conn.execute(
                    "INSERT INTO marriages (user_id, partner_id, marriage_id) VALUES (?, ?, ?)",
                    (str(user_b), str(user_a), mid),
                )
                conn.execute(
                    "INSERT INTO shared_balances (marriage_id, balance) VALUES (?, ?)",
                    (mid, combined_balance),
                )
                conn.execute(
                    "INSERT INTO shared_bank_balances (marriage_id, balance) VALUES (?, ?)",
                    (mid, combined_bank),
                )
                # Zero personal balances to avoid stale values
                conn.execute("INSERT INTO balances(user_id, balance) VALUES(?, 0) ON CONFLICT(user_id) DO UPDATE SET balance=0", (str(user_a),))
                conn.execute("INSERT INTO balances(user_id, balance) VALUES(?, 0) ON CONFLICT(user_id) DO UPDATE SET balance=0", (str(user_b),))
                conn.execute("INSERT INTO bank_balances(user_id, balance) VALUES(?, 0) ON CONFLICT(user_id) DO UPDATE SET balance=0", (str(user_a),))
                conn.execute("INSERT INTO bank_balances(user_id, balance) VALUES(?, 0) ON CONFLICT(user_id) DO UPDATE SET balance=0", (str(user_b),))
                conn.commit()
        return mid

    async def dissolve_marriage(self, user_id: int) -> Optional[tuple[int, int]]:
        rec = await self._marriage_record(user_id)
        if not rec:
            return None
        partner_id, mid = rec
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute("SELECT balance FROM shared_balances WHERE marriage_id = ?", (mid,))
                row = cur.fetchone()
                bal = row["balance"] if row else 0
                half = bal // 2
                other = bal - half
                conn.execute(
                    "INSERT INTO balances(user_id, balance) VALUES(?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = excluded.balance",
                    (str(user_id), half),
                )
                conn.execute(
                    "INSERT INTO balances(user_id, balance) VALUES(?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = excluded.balance",
                    (str(partner_id), other),
                )
                # split bank balance too
                cur_bank = conn.execute("SELECT balance FROM shared_bank_balances WHERE marriage_id = ?", (mid,)).fetchone()
                bank_bal = cur_bank["balance"] if cur_bank else 0
                bank_half = bank_bal // 2
                bank_other = bank_bal - bank_half
                conn.execute(
                    "INSERT INTO bank_balances(user_id, balance) VALUES(?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = excluded.balance",
                    (str(user_id), bank_half),
                )
                conn.execute(
                    "INSERT INTO bank_balances(user_id, balance) VALUES(?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = excluded.balance",
                    (str(partner_id), bank_other),
                )
                conn.execute("DELETE FROM shared_balances WHERE marriage_id = ?", (mid,))
                conn.execute("DELETE FROM shared_bank_balances WHERE marriage_id = ?", (mid,))
                conn.execute("DELETE FROM bank_deposit_cooldowns WHERE owner_key = ?", (f"m:{mid}",))
                conn.execute("DELETE FROM marriages WHERE marriage_id = ?", (mid,))
                conn.commit()
                return half, other

    # Deposit cooldowns (per shared owner)
    async def can_deposit(self, user_id: int, cooldown_seconds: int) -> tuple[bool, float]:
        import time

        marriage = await self._marriage_record(user_id)
        owner_key = self._owner_key(user_id, marriage[1] if marriage else None)
        now = time.time()
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "SELECT last_deposit_ts FROM bank_deposit_cooldowns WHERE owner_key = ?",
                    (owner_key,),
                )
                row = cur.fetchone()
                last = row["last_deposit_ts"] if row else 0
                remaining = (last + cooldown_seconds) - now
                return remaining <= 0, max(0.0, remaining)

    async def mark_deposit(self, user_id: int):
        import time

        marriage = await self._marriage_record(user_id)
        owner_key = self._owner_key(user_id, marriage[1] if marriage else None)
        now = int(time.time())
        async with self._lock:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO bank_deposit_cooldowns (owner_key, last_deposit_ts) VALUES (?, ?) "
                    "ON CONFLICT(owner_key) DO UPDATE SET last_deposit_ts = excluded.last_deposit_ts",
                    (owner_key, now),
                )
                conn.commit()

    async def get_powerup_ready(self, user_id: int, pkey: str) -> bool:
        async with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "SELECT ready FROM powerups WHERE user_id = ? AND pkey = ?",
                    (str(user_id), pkey),
                )
                row = cur.fetchone()
                return bool(row["ready"]) if row else False

    async def set_powerup_ready(self, user_id: int, pkey: str, ready: bool) -> None:
        async with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO powerups (user_id, pkey, ready)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id, pkey) DO UPDATE SET ready = excluded.ready
                    """,
                    (str(user_id), pkey, int(ready)),
                )
                conn.commit()
