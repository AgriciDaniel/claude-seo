---
type: llm
---

PASS if the reply says that the offer has no price (the `price` property is missing) and that this has to be fixed.
FAIL if the missing price is not named, or if the reply calls the markup complete.
