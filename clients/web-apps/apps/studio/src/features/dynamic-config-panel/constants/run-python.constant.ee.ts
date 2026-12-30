import { type UsableToolDto } from "../dtos/tool.dto";
import { ComponentTypeEnum } from "../enums/component-type-enum";
import { ToolAuthenticationTypeEnum } from "../enums/tool-authentication-type-enum";

/** The built-in "Run Python" agent action, stored as a tool entry of this reserved name. */
export const RUN_PYTHON_TOOL = "builtin.run_python";

export const RUN_PYTHON_LABEL = "Run Python";

export const RUN_PYTHON_ACTIONS = [{ label: "Run Python code", value: "run" }];

export const RUN_PYTHON_USABLE_TOOL: UsableToolDto = {
  id: "",
  name: RUN_PYTHON_TOOL,
  type: ComponentTypeEnum.Platform,
  authenticationType: ToolAuthenticationTypeEnum.None,
  isActive: true,
  isVerified: true,
  isDisabled: false,
};
