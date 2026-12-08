import { ApiRequestError } from "../api/client";

export default function ErrorPanel({ error }: { error: ApiRequestError | Error }) {
  const isApiError = error instanceof ApiRequestError;
  const detail = isApiError ? error.detail : null;

  return (
    <div className="rounded-lg border border-risk bg-risk-light p-4" role="alert">
      <p className="text-sm font-semibold text-risk">
        {isApiError ? `Request failed (HTTP ${error.status})` : "Request failed"}
      </p>
      {Array.isArray(detail) ? (
        <ul className="mt-2 space-y-1 font-mono text-xs text-risk">
          {detail.map((d, i) => (
            <li key={i}>
              · {d.loc.filter((part) => part !== "body").join(".")}: {d.msg}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-1 text-sm text-risk">{error.message}</p>
      )}
      <p className="mt-2 text-xs text-risk/80">
        Check that the backend is running at the configured API URL and that all required fields are filled in.
      </p>
    </div>
  );
}
