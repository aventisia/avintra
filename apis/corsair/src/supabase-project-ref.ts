type ProjectSummary = { id?: unknown; ref?: unknown; name?: unknown };

export type ProjectRefResolution =
  | { ref: string }
  | { error: string };

function projectRef(project: ProjectSummary): string | undefined {
  const value = project.ref ?? project.id;
  return typeof value === "string" && value.length > 0 ? value : undefined;
}

export async function resolveSupabaseProjectRef(
  listAllProjects: (input: Record<string, never>) => Promise<unknown>,
): Promise<ProjectRefResolution> {
  let projects: unknown;
  try {
    projects = await listAllProjects({});
  } catch (err: any) {
    return {
      error: `Missing required field 'ref' (Supabase project ref) and the project list could not be read: ${err?.message ?? String(err)}`,
    };
  }

  const known = (Array.isArray(projects) ? projects : [])
    .map((project: ProjectSummary) => ({
      ref: projectRef(project),
      name: typeof project?.name === "string" ? project.name : undefined,
    }))
    .filter((project): project is { ref: string; name: string | undefined } =>
      Boolean(project.ref),
    );

  if (known.length === 1) return { ref: known[0].ref };
  if (known.length === 0) {
    return {
      error:
        "Missing required field 'ref' (Supabase project ref) and the connected Supabase account has no projects.",
    };
  }
  const choices = known
    .map((project) => `${project.name ?? "unnamed"} (ref: ${project.ref})`)
    .join(", ");
  return {
    error: `Missing required field 'ref'. Retry with the Supabase project ref of one of: ${choices}`,
  };
}
