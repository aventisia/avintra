import type { JobsTableRowDto } from "../dtos/jobs-table-row-dto";

/** The execution location, followed by the runner version the job started on when known. */
export const formatExecutionLocation = ({
  executionLocation,
  runnerVersion,
}: Pick<JobsTableRowDto, "executionLocation" | "runnerVersion">) =>
  runnerVersion ? `${executionLocation} (v${runnerVersion})` : executionLocation;
