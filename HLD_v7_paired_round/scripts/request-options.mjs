// DSH invokes this waterfall before the candidate's cost reservation. These
// are the same explicit solver options used by the TB2 shared-budget plugin.
export const name = 'hld-request-options';

export function apply(ctx) {
  ctx.on('agent/request', async (_payload, next) => ({
    ...await next(), temperature: 0, reasoningEffort: 'off', maxTokens: 16384
  }));
}
