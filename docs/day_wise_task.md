### Day-wise task list — current status

#### ✅ Day 1 — Core acquisition, schema, integrity (COMPLETE)

*   Unified Event Model, ADB acquisition (calls/SMS/contacts), SHA-256 hashing, hash-chained audit log, live tamper-detection proof
    

#### ✅ Day 2 — Media + API (COMPLETE)

*   Media metadata acquisition, FastAPI backend with 4 endpoints, keyword/date filtering, /docs explorer
    

#### ✅ Day 3 — Deleted-data recovery (COMPLETE, and exceeded scope)

*   WAL-mode recovery + pytest validation
    
*   Rollback-journal-mode recovery + pytest validation (added because a real device needed it)
    
*   Real recovery proof against emulator-acquired, root-pulled Android SMS database
    
*   **Bonus:** wired recovery directly into main.py/evidence.json, and confirmed it's searchable via your API (this was originally scheduled as Day 4 work — you're a day ahead)
    

#### 🔲 Day 4 — originally: "integration into Unified Event Model, surfaced through API/dashboard"

**Already done** as part of Day 3overrun. What's genuinely left from the broader plan:

*   Test recovery against a **larger, multi-page** WAL/journal file (only tested small, single-fragment cases so far)
    
*   Cross-validate your carver's output against **FQLite or Undark** on the same test database (a named evaluation criterion — "depth and accuracy of recovery" — worth doing before the deadline, not just nice-to-have)
    

#### 🔲 Day 5 — WhatsApp decrypt + carve (bonus track, rooted device only)

*   Integrate **wa-crypt-tools** to decrypt a real msgstore.db.crypt14/15 from your own rooted device/emulator
    
*   Run your existing journal/WAL parser on the decrypted output
    
*   Clearly label this as the "enhanced/rooted" path in documentation and demo
    

#### 🔲 Day 6 — Dashboard UI

*   React + Tailwind frontend consuming your existing FastAPI endpoints
    
*   Keyword search box, date-range filter, categorized views (calls/contacts/media/chats)
    
*   Visual distinction for recovered/carved vs. live events (e.g., a badge)
    
*   Aho-Corasick keyword auto-flagging (Section 1 of your original guide) — not yet built anywhere
    
*   Usability pass: have someone unfamiliar with the tool try to find something in under 2 minutes
    

#### 🔲 Day 7 — Buffer / polish

*   Finish cross-validation (if not done Day 4)
    
*   Finalize documentation (merge all daily reports into one clean final report, as discussed earlier)
    
*   Rehearse the two-track demo narrative (non-root live acquisition → rooted recovery → dashboard)