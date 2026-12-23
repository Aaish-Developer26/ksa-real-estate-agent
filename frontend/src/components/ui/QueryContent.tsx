import type { ReactNode } from "react";

import { ApiError } from "../../api/client";
import type { QueryLike } from "../../api/queryLike";
import { ErrorState } from "./ErrorState";

interface QueryContentProps<T> {
  query: QueryLike<T>;
  skeleton: ReactNode;
  errorTitle: string;
  isEmpty: (data: T) => boolean;
  empty: ReactNode;
  children: (data: T) => ReactNode;
}

function describeError(error: Error): string {
  if (error instanceof ApiError && error.isNetworkError) {
    return "The API server is unreachable. Check that the backend is running, then retry.";
  }
  return error.message;
}

/**
 * Renders the loading / error / empty / data states of one query.
 * A failed refetch keeps showing the last good data under the error banner.
 */
export function QueryContent<T>({ query, skeleton, errorTitle, isEmpty, empty, children }: QueryContentProps<T>) {
  if (query.isPending) return skeleton;

  const error = query.error && (
    <ErrorState
      title={errorTitle}
      message={describeError(query.error)}
      onRetry={() => void query.refetch()}
      isRetrying={query.isFetching}
    />
  );
  if (query.data === undefined) return error;

  const content = isEmpty(query.data) ? empty : children(query.data);
  if (!error) return content;
  return (
    <div className="flex flex-col gap-4">
      {error}
      {content}
    </div>
  );
}
