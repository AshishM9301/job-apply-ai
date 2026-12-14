import { createClient, type RedisClientType } from "redis";
import {
  SessionStoreUnavailableError,
  type Clock,
  type SessionRecord,
  type SessionStore,
} from "./types";

function keyFor(sid: string): string {
  return `sess:${sid}`;
}

function parseRecord(fields: Record<string, string>): SessionRecord | null {
  const values = ["created", "lastSeen", "absoluteExpiry"].map((name) =>
    Number(fields[name]),
  );
  if (values.some((value) => !Number.isFinite(value))) return null;
  return {
    created: values[0] as number,
    lastSeen: values[1] as number,
    absoluteExpiry: values[2] as number,
  };
}

/**
 * Deterministic in-memory store for offline tests. Records are keyed only by
 * `sess:{sid}` and expire lazily according to the injected clock.
 */
export class MemorySessionStore implements SessionStore {
  private readonly records = new Map<string, { record: SessionRecord; expiry: number }>();

  /** Write log used by tests to prove that queries do not mutate state. */
  readonly writes: string[] = [];

  constructor(private readonly clock: Clock) {}

  async get(sid: string): Promise<SessionRecord | null> {
    const entry = this.records.get(keyFor(sid));
    if (entry === undefined) return null;
    if (entry.expiry <= this.clock.now()) {
      this.records.delete(keyFor(sid));
      return null;
    }
    return { ...entry.record };
  }

  async create(sid: string, record: SessionRecord, idleTtl: number): Promise<void> {
    this.records.set(keyFor(sid), {
      record: { ...record },
      expiry: this.clock.now() + idleTtl,
    });
    this.writes.push("create");
  }

  async refresh(sid: string, record: SessionRecord, ttl: number): Promise<void> {
    this.records.set(keyFor(sid), {
      record: { ...record },
      expiry: this.clock.now() + ttl,
    });
    this.writes.push("refresh");
  }

  async delete(sid: string): Promise<void> {
    this.records.delete(keyFor(sid));
    this.writes.push("delete");
  }
}

/**
 * Redis-backed session store. The client is created and connected on first
 * use only, so importing this module never requires Redis or a secret.
 */
export class RedisSessionStore implements SessionStore {
  private clientPromise: Promise<RedisClientType> | null = null;

  constructor(
    private readonly url: string,
    private readonly clock: Clock,
  ) {}

  private async client(): Promise<RedisClientType> {
    if (this.clientPromise === null) {
      const client = createClient({ url: this.url });
      this.clientPromise = client
        .connect()
        .then(() => client)
        .catch(() => {
          this.clientPromise = null;
          throw new SessionStoreUnavailableError();
        });
    }
    return this.clientPromise;
  }

  async get(sid: string): Promise<SessionRecord | null> {
    try {
      const client = await this.client();
      const fields = await client.hGetAll(keyFor(sid));
      return parseRecord(fields);
    } catch (error) {
      if (error instanceof SessionStoreUnavailableError) throw error;
      throw new SessionStoreUnavailableError();
    }
  }

  async create(sid: string, record: SessionRecord, idleTtl: number): Promise<void> {
    try {
      const client = await this.client();
      await client.hSet(keyFor(sid), {
        created: String(record.created),
        lastSeen: String(record.lastSeen),
        absoluteExpiry: String(record.absoluteExpiry),
      });
      await client.expire(keyFor(sid), idleTtl);
    } catch (error) {
      if (error instanceof SessionStoreUnavailableError) throw error;
      throw new SessionStoreUnavailableError();
    }
  }

  async refresh(sid: string, record: SessionRecord, ttl: number): Promise<void> {
    try {
      const client = await this.client();
      await client.hSet(keyFor(sid), { lastSeen: String(record.lastSeen) });
      await client.expire(keyFor(sid), Math.max(0, ttl));
    } catch (error) {
      if (error instanceof SessionStoreUnavailableError) throw error;
      throw new SessionStoreUnavailableError();
    }
  }

  async delete(sid: string): Promise<void> {
    try {
      const client = await this.client();
      await client.del(keyFor(sid));
    } catch (error) {
      if (error instanceof SessionStoreUnavailableError) throw error;
      throw new SessionStoreUnavailableError();
    }
  }
}

let sharedStore: RedisSessionStore | null = null;
let sharedUrl: string | null = null;

/** Lazily construct the process-wide Redis store; never called at import time. */
export function getRedisSessionStore(url: string | null, clock: Clock): RedisSessionStore {
  if (url === null) throw new SessionStoreUnavailableError();
  if (sharedStore === null || sharedUrl !== url) {
    sharedStore = new RedisSessionStore(url, clock);
    sharedUrl = url;
  }
  return sharedStore;
}
