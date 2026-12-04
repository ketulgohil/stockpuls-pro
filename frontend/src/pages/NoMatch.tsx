import { Link } from 'react-router-dom';
import { Card, CardBody } from '@/components/ui/card';
import { Button } from '@/components/ui/button';

export default function NoMatch() {
  return (
    <Card className="mx-auto w-full max-w-xl">
      <CardBody className="flex flex-col items-start gap-3 p-6 sm:p-8">
        <h1 className="text-2xl font-semibold">Page not found</h1>
        <p className="text-sm text-muted-foreground">Check the address or return to the dashboard.</p>
        <Button asChild>
          <Link to="/">Open dashboard</Link>
        </Button>
      </CardBody>
    </Card>
  );
}
