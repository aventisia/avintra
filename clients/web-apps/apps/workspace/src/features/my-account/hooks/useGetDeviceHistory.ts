import { useEffect, useState } from "react";

import { browserImages } from "../constants/browsers";
import type { ActiveSessionDto } from "../dtos/active-session-dto";
import { useFetchActiveSessions } from "./useFetchActiveSessions";

const getImageSourceOfBrowser = (browserType: string) => {
  const src = browserImages.find((f) => browserType.includes(f.name));
  return src?.image;
};

const useGetDeviceHistory = () => {
  const [isLoading, setIsLoading] = useState(true);
  const [activeSessions, setActiveSessions] = useState<ActiveSessionDto[]>([]);
  const { data: activeSessionsData } = useFetchActiveSessions();
  useEffect(() => {
    const fetchGetMyAccountInfo = async () => {
      setIsLoading(true);
      try {
        if (activeSessionsData) setActiveSessions(activeSessionsData?.data);
      } catch (error) {
        console.error(error);
      } finally {
        setIsLoading(false);
      }
    };

    fetchGetMyAccountInfo();
  }, [activeSessionsData]);
  return {
    isLoading,
    activeSessions,
    getImageSourceOfBrowser,
  };
};

export default useGetDeviceHistory;
