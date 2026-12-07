import { memo } from "react";

import { NodeSelector } from "@/features/action-selector/components";
import AddInputsOutputsDialog from "@/features/add-input-output/components/AddInputsOutputsDialog";
import ShortcutsDialog from "@/features/keyboard-shortcuts/KeyboardShortcutsDialog";
import { SaveAsTemplateDialog } from "@/features/save-as-template/components/SaveAsTemplateDialog";
import { SearchCommandDialog } from "@/features/search/componets";
import ShareAccessDialog from "@/features/share-access/components";
import { StudioPreferences } from "@/features/studio-preferences/components";

export const ReactFlowDialogWrapper = memo(() => {
  return (
    <>
      <NodeSelector />
      <SearchCommandDialog />
      <ShareAccessDialog />
      <AddInputsOutputsDialog />
      <StudioPreferences />
      <SaveAsTemplateDialog />
      <ShortcutsDialog />
    </>
  );
});
