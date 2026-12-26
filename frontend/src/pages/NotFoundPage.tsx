import { Link } from "react-router-dom";

export function NotFoundPage() {
  return (
    <div className="page">
      <div className="state-block state-empty">
        <div>
          <strong>Page not found</strong>
          <p>The screen you requested does not exist in this demo.</p>
          <Link to="/" className="btn btn-primary btn-small">
            Go to start
          </Link>
        </div>
      </div>
    </div>
  );
}
