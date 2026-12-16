"use client";

import { useEffect } from "react";
import { Shield, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { logger } from "@/lib/logger";

export default function AssistantsControlBoardError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    logger.error("Assistants control board error", {}, error);
  }, [error]);

  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center p-6">
      <div className="flex h-20 w-20 items-center justify-center rounded-full bg-destructive/10">
        <Shield className="h-10 w-10 text-destructive" />
      </div>

      <div className="mt-6 max-w-md space-y-2 text-center">
        <h2 className="text-2xl font-semibold tracking-tight">
          Couldn&apos;t Load Assistants Control Board
        </h2>
        <p className="text-muted-foreground">
          There was an error loading the multi-engine assistants control board.
          Please try again.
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
}
