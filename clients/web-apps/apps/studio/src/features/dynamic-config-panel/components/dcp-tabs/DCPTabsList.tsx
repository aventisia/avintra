import { cn } from "@avplatform/ui/lib";
import { SEGMENTED_TABS_LIST_CLASS, TabsList } from "@avplatform/ui/tabs";

export const DCPTabsList = ({
  className,
  children,
  ariaLabel,
}: {
  children: React.ReactNode;
  className?: string;
  ariaLabel?: string;
}) => {
  return (
    <TabsList aria-label={ariaLabel} className={cn(SEGMENTED_TABS_LIST_CLASS, className)}>
      {children}
    </TabsList>
  );
};
