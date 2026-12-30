import { format, startOfDay, subDays } from "date-fns";
import { useSearchParams } from "react-router-dom";

import { DATE_FORMAT, DateRange, paramsToRange } from "@/utils/date-range.util";

import { useHistoryLimitDays } from "./useHistoryLimitDays.hook";

/**
 * Returns the `from` and `to` dates to request, from the URL or the picker, within the plan's history limit.
 */
export const useHistoryDateRange = (dateRange: DateRange | undefined) => {
  const [searchParams] = useSearchParams();
  const historyLimitDays = useHistoryLimitDays();

  const urlRange = paramsToRange(searchParams.get("from"), searchParams.get("to"));
  let effectiveDateRange = urlRange ?? dateRange;

  const earliestReadable = historyLimitDays
    ? subDays(startOfDay(new Date()), historyLimitDays - 1)
    : undefined;
  if (effectiveDateRange?.from && earliestReadable && effectiveDateRange.from < earliestReadable) {
    effectiveDateRange = { from: earliestReadable, to: effectiveDateRange.to };
  }

  return {
    from: format(effectiveDateRange!.from!, DATE_FORMAT),
    to: format(effectiveDateRange!.to!, DATE_FORMAT),
  };
};
