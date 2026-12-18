import type { ReactNode } from "react";

import { VoiceTabHeading } from "@/features/voice-builder/components/VoiceTabHeading";

import type { AiNodeTab } from "../../constants/ai-node-tabs.constant";
import { ConfigFieldCard } from "../fields-for-form/ConfigFieldCard";

type AiNodeTabBodyProps = {
  tab: AiNodeTab;
  /** The tab's rendered input fields by field name; fields hidden by their conditions are absent. */
  fields: ReadonlyMap<string, ReactNode>;
};

/** One AI node settings tab: its heading, then its fields grouped into labelled cards. */
export const AiNodeTabBody = ({ tab, fields }: AiNodeTabBodyProps) => {
  const framedNames = new Set(tab.cards.flatMap((card) => card.fields));
  const unframed = [...fields].filter(([name]) => !framedNames.has(name));

  return (
    <div className="space-y-4 pb-2">
      <div className="space-y-1">
        <VoiceTabHeading label={tab.label} title={tab.title} />
        <p className="text-hint text-muted-foreground">{tab.description}</p>
      </div>

      {tab.cards.map((card) => {
        const items = card.fields.flatMap((name) => (fields.has(name) ? [fields.get(name)] : []));
        if (items.length === 0) return null;

        return (
          <ConfigFieldCard
            key={card.title}
            Icon={card.Icon}
            tone={card.tone}
            label={card.label}
            title={card.title}
            description={card.description}
          >
            <div className="space-y-3.5">{items}</div>
          </ConfigFieldCard>
        );
      })}

      {unframed.map(([, field]) => field)}
    </div>
  );
};
