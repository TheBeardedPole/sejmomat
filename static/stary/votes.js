// Whether a vote passed, as sejmomat/votes.py decides it (tests/test_votes.py checks the two agree
// on every vote of the term). window.SM_VOTES in the browser, module.exports under Node.
(function (root) {
  "use strict";
  const V = {
    CODES: ["Y", "N", "A", "X"],   // for, against, abstained, did not vote
    API_CODE: { YES: "Y", NO: "N", ABSTAIN: "A", ABSENT: "X" },   // the Sejm API's ballots
    // with these numbers (fractions allowed) under the rule: simple and absolute majorities
    // compare the sides, the rest need `need` votes for
    passes(y, n, a, kind, need) {
      if (kind === "SIMPLE_MAJORITY") return y > n;
      if (kind === "ABSOLUTE_MAJORITY") return y > n + a;
      return y >= need;
    },
    // how far the result is from turning, in votes: positive passes, zero or less fails
    margin(y, n, a, kind, need) {
      if (kind === "SIMPLE_MAJORITY") return y - n;
      if (kind === "ABSOLUTE_MAJORITY") return y - n - a;
      return y - need + 1;
    },
    // a vote as the Sejm records it: yes, no, abstain, majorityType, majorityVotes
    passed: (v) => V.passes(v.yes, v.no, v.abstain || 0, v.majorityType, v.majorityVotes || 0),
  };
  if (typeof module !== "undefined" && module.exports) module.exports = V;
  else root.SM_VOTES = V;
})(typeof window !== "undefined" ? window : globalThis);
