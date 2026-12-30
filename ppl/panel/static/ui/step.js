import { useState } from "../vendor/htm-preact.mjs";
import { post, runJob } from "../api.js";

export function useStepRunner(step, onDone) {
  const [busy, setBusy] = useState(false);
  const [log, setLog] = useState([]);
  const [error, setError] = useState(null);
  // Answers the error code of a refused step, null for one that ran.
  const run = async (answers, hash) => {
    setBusy(true);
    setError(null);
    setLog([]);
    const lines = [];
    let refused = null;
    try {
      const result = await runJob(post("/api/setup/" + step, { answers: answers || {}, hash }),
        (more) => {
          lines.push(...more);
          setLog((old) => old.concat(more));
        });
      if (result.failed && result.failed.length) {
        setError(result.reasons[step] || "the step did not complete");
      } else if (onDone) {
        await onDone(result, lines);
      }
    } catch (e) {
      refused = e.code || "UNKNOWN";
      setError(e.message);
    }
    setBusy(false);
    return refused;
  };
  return { busy, log, error, run };
}
