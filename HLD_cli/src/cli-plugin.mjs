// Default profile for the new HLD candidate; legacy behavior remains available
// with either flag explicitly set to 0 for paired ablations.
process.env.HLD_CLI_CRITIC ??= '1';
process.env.HLD_COMPACT_ROLES ??= '1';
export * from './plugin.mjs';
