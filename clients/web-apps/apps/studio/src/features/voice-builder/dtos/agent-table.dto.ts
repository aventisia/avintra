/**
 * Subset of the backend `AgentTableDto` the manager picker needs.
 */
export interface AgentTableDto {
  /** ID of the flow version. */
  id: string;

  /** ID of the flow this version is associated with. */
  refId: string;

  /** Name of the flow. */
  name: string | null;

  /** Type of the flow. */
  type: string;

  /** Whether the version has been published. */
  isPublished: boolean;

  /** Whether the version has been archived. */
  isArchived: boolean;
}
