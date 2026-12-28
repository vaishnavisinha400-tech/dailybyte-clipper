export default function Loading() {
  return (
    <div aria-label="Loading" className="space-y-4">
      <div className="h-9 w-56 animate-pulse rounded-lg bg-secondary" />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="card h-28 animate-pulse" />
        ))}
      </div>
      <div className="card h-56 animate-pulse" />
    </div>
  );
}
