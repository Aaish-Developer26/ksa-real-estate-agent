/**
 * The slice of a React Query result the UI renders from. A single
 * `useQuery` result satisfies it, and so does a combined `useQueries` result.
 */
export interface QueryLike<T> {
  data: T | undefined;
  error: Error | null;
  isPending: boolean;
  isFetching: boolean;
  refetch: () => Promise<unknown>;
}
