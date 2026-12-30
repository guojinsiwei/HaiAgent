// Append once to the static Solver-only policy at assembly time.
// No tool registry changes. No call rewriting, queuing, or automatic execution.
export function independentReadHint(enabled) {
  return enabled === true ? [
    'When two or three small, distinct read-only inspections on this route are already justified and their inputs are known, request them together as separate native tool calls in one response.',
    'Use only available read, grep or glob tools with narrow scope. Wait for all receipts before deciding. Keep dependent steps, uncertain targets, shell commands and state changes separate. Never add work to fill a batch.'
  ].join(' ') : '';
}
