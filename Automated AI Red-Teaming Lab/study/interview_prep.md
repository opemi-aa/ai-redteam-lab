# Senior Security Engineer: Interview Prep

Design-scenario questions and how to answer them. The point is not to memorise
answers, it is to run every system through a fixed lens so any "make this X"
question becomes fill-in-the-blanks.

---

## The move that separates senior from junior

Ask clarifying questions BEFORE answering. A junior jumps to a solution. A
senior asks: How many users? Read/write ratio? Sensitivity of the data? What is
the current bottleneck? This buys thinking time and shows you do not solve blind.
Interviewers score this heavily.

---

## Lens 1: "Make this scale"

Run the system through these, in order:

1. Find the bottleneck first. Scaling the wrong layer is wasted. CPU, database,
   or network?
2. Go stateless so you can run many copies behind a load balancer (horizontal
   scaling).
3. Cache the reads (CDN at the edge, Redis in the middle). Most traffic is reads.
4. Database: read replicas first, then sharding/partitioning when writes are the
   limit. Connection pooling.
5. Make slow work async. Put it on a queue (Kafka/SQS) so the user is not
   waiting.
6. Protect yourself with backpressure: rate limiting and graceful degradation so
   load does not cascade into an outage.

---

## Lens 2: "Make this secure"

Run the system through these:

1. Draw the trust boundaries. Where does data cross from untrusted to trusted?
   That is where controls go (STRIDE thinking).
2. AuthN then AuthZ. Prove who you are, then check what you are allowed to do, on
   EVERY request, server-side (IDOR/BOLA lives here).
3. Least privilege + blast radius. If this component is popped, what can it
   reach? Segment it.
4. Validate input, encode output. Injection and XSS.
5. Secrets + encryption. TLS in transit, encryption at rest, secrets in a vault
   not in code.
6. Detect and respond. Audit logging, anomaly detection, rate limiting against
   abuse.

The senior kicker: always name the TENSION between the two lenses. Example:
"Adding a cache scales reads, but if I cache authenticated responses I risk
serving one user's data to another, so the cache key must include the user's
identity." Naming that tradeoff out loud is what gets you the offer.

---

## Worked scenarios

### A. Money-transfer API (the race-condition case)
- Scale: stateless app servers, DB handles the transfer atomically as single
  source of truth, queue downstream work (notifications, ledger updates).
- Secure: AuthZ that sender owns the account (IDOR), atomic balance update with
  row locking, idempotency keys, audit log every transfer, rate-limit against
  enumeration and abuse.
- Tension: cannot cache a balance aggressively, it must be correct the instant
  money moves. Consistency beats speed here.

### B. Bank chatbot (Ada, my own lab)
- Scale: the LLM call is the bottleneck, so cache common answers, queue requests,
  put a smaller model in front to triage.
- Secure: treat the whole model as an untrusted component. No secrets in the
  system prompt (F-1), filter output before it reaches the user, validate
  anything the model wants to DO (tool calls), rate-limit per user.
- Tension: caching answers speeds it up but a cached response could leak one
  customer's context to another. Cache only non-personalised answers.

### C. Login / authentication service
- Scale: stateless with tokens (JWT) so any server can validate without a DB hit,
  cache session lookups in Redis.
- Secure: hash passwords (bcrypt/argon2), atomic attempt-counter for lockout (the
  race condition again), MFA, short token lifetimes, detect credential stuffing.
- Tension: stateless JWTs scale beautifully but you cannot instantly revoke one.
  Add short expiry plus a revocation list, trading a little scale back for
  control.

### D. File upload
- Scale: upload straight to object storage (S3), serve via CDN, process async.
- Secure: validate file type by content not extension, scan for malware, store
  outside the web root, generate a new random filename, serve from a separate
  domain to contain any stored XSS.
- Tension: letting the client upload directly to S3 scales and saves your
  servers, but the pre-signed URL must be locked down so it cannot overwrite
  other files.

---

## The pattern to internalise

Clarify -> find the bottleneck or the trust boundary -> apply the standard moves
-> name the tradeoff. Four beats, every time, for any system they throw at you.

---

## TODO: expand to a bank-of-25

Harder scenarios still to add (asked for, not yet written):
- Multi-region / data residency (relevant to EU, GDPR, DORA)
- Microservices service-to-service auth (mTLS, service mesh)
- API gateway design
- Secrets rotation
- Zero-trust architecture
- Rate-limiting design across distributed nodes
- Logging pipeline that does not itself leak PII
