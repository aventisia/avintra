type Props = {
  /** Menu path to the page, e.g. "Configure › Vault". */
  where: string;
  /** Roles that see the page, by their display names. */
  roles: string;
  /** Editions that include the page, e.g. "All editions" or "Avintra Cloud". */
  editions: string;
};

/** The "where, who, which editions" summary under a workspace page's introduction. */
export default function PageInfo({ where, roles, editions }: Props) {
  const rows: [string, string][] = [
    ["Where to find it", where],
    ["Who can use it", roles],
    ["Available in", editions],
  ];
  return (
    <dl className="mt-6 grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 rounded-lg border border-gray-200 px-5 py-4 text-sm dark:border-neutral-800">
      {rows.map(([term, value]) => (
        <div key={term} className="contents">
          <dt className="font-semibold">{term}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
