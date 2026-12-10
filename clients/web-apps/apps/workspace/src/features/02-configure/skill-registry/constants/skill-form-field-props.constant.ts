import { InputFieldProps, SwitchFieldProps, TextareaFieldProps } from "@avplatform/ui/form";

// Name
const nameProps: InputFieldProps = {
  autoFocus: true,
  name: "name",
  label: "Unique name",
  isRequired: true,
  placeholder: "e.g. pdf-report-generator",
  description:
    "A **unique** name for your skill.\n\n- **Format:** lowercase letters (a-z), numbers (0-9) and single hyphens (`-`) only, in kebab-case (e.g. `pdf-report-generator`).\n- **Max length:** 255 characters.\n- **Cannot be changed** after creation.",
};

// Description
const descriptionProps: TextareaFieldProps = {
  name: "description",
  label: "Description",
  description: "A short summary of what the skill does.",
  placeholder: "What does this skill do?",
  className: "min-h-[6rem]",
};

// GitHub URL
const githubUrlProps: InputFieldProps = {
  name: "githubUrl",
  label: "GitHub URL",
  isRequired: true,
  placeholder: "https://github.com/owner/repo/tree/main/skills/my-skill",
  description:
    "A **public** repo, subfolder, or raw `SKILL.md` URL. Private repos needing a token are rejected.",
};

// Is Disabled
const isDisabledProps: SwitchFieldProps = {
  name: "isDisabled",
  label: "Disable record",
  description: "Disable this record if it's been outdated, or not required anymore",
};

export { descriptionProps, githubUrlProps, isDisabledProps, nameProps };
