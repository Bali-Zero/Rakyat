"use client";

import { useEffect } from "react";
import { RefreshCw, type LucideIcon } from "lucide-react";
import { logger } from "@/lib/logger";
import { Button } from "./button";

interface RouteErrorProps {
  error: Error & { digest?: string };
  reset: () => void;
}

export function createRouteError(
  title: string,
  Icon: LucideIcon,
  logMessage = `${title} Error`,
) {
  return function RouteError({ error, reset }: RouteErrorProps) {
    useEffect(() => {
      logger.error(logMessage, {}, error);
    }, [error]);

    return (
      <div className="flex min-h-[60vh] flex-col items-center justify-center p-6">
        <div className="flex h-20 w-20 items-center justify-center rounded-full bg-destructive/10">
          <Icon className="h-10 w-10 text-destructive" />
        </div>

        <div className="mt-6 text-center space-y-2 max-w-md">
          <h2 className="text-2xl font-semibold tracking-tight">
            {`Couldn't Load ${title}`}
          </h2>
          <p className="text-muted-foreground">
            There was an error loading this page. Please try again or contact
            support if the problem persists.
          </p>
        </div>

        <div className="mt-8 flex gap-3">
          <Button onClick={() => reset()} variant="default">
            <RefreshCw className="mr-2 h-4 w-4" />
            Try Again
          </Button>
        </div>
      </div>
    );
  };
}
