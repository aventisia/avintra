export type CredentialPickerOption = {
  value: string;
  label: string;
  description?: string;
  disabled?: boolean;
  /** Vault credential type, for callers that draw a different icon per option. */
  type?: string;
};

/** Filters credentials by a case-insensitive match on the name or description. */
export const filterCredentialOptions = (
  options: CredentialPickerOption[],
  search: string,
): CredentialPickerOption[] => {
  const query = search.trim().toLowerCase();
  if (!query) return options;

  return options.filter(
    (option) =>
      option.label.toLowerCase().includes(query) ||
      option.description?.toLowerCase().includes(query),
  );
};
