import { getStructuredSchema, listOperations } from "corsair";

/** A tool descriptor derived from the corsair instance in-process. */
export type CorsairTool = {
  path: string;
  plugin: string;
  description?: string;
  input: any;
  output: any;
};

/** Introspect a corsair instance for the tools of its registered plugins. */
export function listTools(corsair: unknown): CorsairTool[] {
  const operations = listOperations(corsair as any);
  const paths = operations.split("\n").filter(Boolean);
  return paths.map((path) => {
    const schema = getStructuredSchema(corsair as any, path);
    return {
      path,
      plugin: path.split(".")[0],
      description: schema?.description,
      input: schema?.input,
      output: schema?.output,
    };
  });
}
