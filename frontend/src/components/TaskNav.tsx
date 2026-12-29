import { Link } from "react-router-dom";

export function TaskNav({ label, active, items }: {
  label: string;
  active: string;
  items: [string, string, number?][];
}) {
  return (
    <nav className="task-nav" aria-label={label}>
      {items.map(([id, title, count]) => (
        <Link key={id} to={`#${id}`} aria-current={active === id ? "page" : undefined}>
          {title}{count !== undefined && count > 0 && <span>{count}</span>}
        </Link>
      ))}
    </nav>
  );
}
