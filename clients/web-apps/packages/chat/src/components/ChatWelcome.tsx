import { type ReactNode } from "react";

type ChatWelcomeProps = {
  title: string;
  description?: string;
  badge?: ReactNode;
};

/** The empty-thread heading for hosts that have no greeting of their own. */
export const ChatWelcome = ({ title, description, badge }: ChatWelcomeProps) => (
  <div className="text-center">
    {badge && <div className="mb-3 flex justify-center">{badge}</div>}
    <h2 className="text-[1.75rem] font-semibold leading-tight tracking-tight text-ink sm:text-[2rem]">
      {title}
    </h2>
    {description && <p className="mt-2 text-base text-ink-2">{description}</p>}
  </div>
);
