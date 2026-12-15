import React from 'react';
import { Card, CardHeader } from '../ui/brand';

/** No updates service yet: a calm empty box. Nothing is fetched. */
export function UpdatesBox() {
  return (
    <Card className="p-5" data-testid="home-updates">
      <CardHeader title="Updates" />
      <p className="text-sm text-muted">No updates right now.</p>
    </Card>
  );
}
