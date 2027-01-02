import timezones from "timezones-list";

import { TriggerFrequencyTypesEnum } from "@/enums/trigger-frequency-types-enum";

import { type TriggerPrefill } from "../../stores/trigger-prefill-store";
import { numbersToWeekdays } from "../constants/form-utils";

const numbers = (value: unknown, max: number) =>
  Array.isArray(value)
    ? value.filter((day) => Number.isInteger(day) && day >= 1 && day <= max)
    : [];

const isTimezone = (zone?: string) => timezones.some((entry) => entry.tzCode === zone);

/** Form values for a proposed schedule; anything the form cannot hold falls back to its default. */
export const toScheduleFormValues = (schedule: NonNullable<TriggerPrefill["schedule"]>) => {
  const frequency = Object.keys(TriggerFrequencyTypesEnum).includes(schedule.frequency ?? "")
    ? (schedule.frequency as keyof typeof TriggerFrequencyTypesEnum)
    : "Daily";
  const browserZone = Intl.DateTimeFormat().resolvedOptions().timeZone;

  return {
    frequency,
    interval: String(schedule.interval && schedule.interval > 0 ? schedule.interval : 1),
    atTime: /^([01]\d|2[0-3]):[0-5]\d$/.test(schedule.atTime ?? "") ? schedule.atTime! : "00:00",
    weekdays: numbersToWeekdays(numbers(schedule.weekdays, 7)),
    monthDays: numbers(schedule.monthDays, 31).map(String),
    timezone: isTimezone(schedule.timezone)
      ? schedule.timezone!
      : isTimezone(browserZone)
        ? browserZone
        : "",
  };
};
