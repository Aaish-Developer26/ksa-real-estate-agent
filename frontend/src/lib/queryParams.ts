/**
 * Typed codecs for URL search params. Invalid or missing values parse to
 * the default; values equal to the default serialise to null (dropped from
 * the URL) so shared links stay short.
 */

export interface ParamCodec<T> {
  parse(raw: string | null): T;
  serialize(value: T): string | null;
}

export type ParamSchema = Record<string, ParamCodec<unknown>>;

export type ParamValues<S extends ParamSchema> = {
  [K in keyof S]: S[K] extends ParamCodec<infer T> ? T : never;
};

export function stringParam(fallback = ""): ParamCodec<string> {
  return {
    parse: (raw) => (raw === null || raw.trim() === "" ? fallback : raw),
    serialize: (value) => (value === fallback ? null : value),
  };
}

export function intParam(fallback: number, min: number, max: number): ParamCodec<number> {
  return {
    parse: (raw) => {
      const value = raw === null ? Number.NaN : Number(raw);
      return Number.isInteger(value) && value >= min && value <= max ? value : fallback;
    },
    serialize: (value) => (value === fallback ? null : String(value)),
  };
}

export function boolParam(fallback = false): ParamCodec<boolean> {
  return {
    parse: (raw) => (raw === "true" ? true : raw === "false" ? false : fallback),
    serialize: (value) => (value === fallback ? null : String(value)),
  };
}

export function enumParam<const T extends string>(values: readonly T[], fallback: T): ParamCodec<T> {
  return {
    parse: (raw) => values.find((value) => value === raw) ?? fallback,
    serialize: (value) => (value === fallback ? null : value),
  };
}

export function parseParams<S extends ParamSchema>(schema: S, params: URLSearchParams): ParamValues<S> {
  const entries = Object.entries(schema).map(([key, codec]) => [key, codec.parse(params.get(key))]);
  return Object.fromEntries(entries) as ParamValues<S>;
}

/** Returns new params with `patch` applied; keys outside the patch are left untouched. */
export function applyParams<S extends ParamSchema>(
  schema: S,
  current: URLSearchParams,
  patch: Partial<ParamValues<S>>,
): URLSearchParams {
  const next = new URLSearchParams(current);
  for (const key of Object.keys(patch)) {
    const codec = schema[key];
    if (codec === undefined) continue;
    const serialized = codec.serialize(patch[key]);
    if (serialized === null) next.delete(key);
    else next.set(key, serialized);
  }
  return next;
}
