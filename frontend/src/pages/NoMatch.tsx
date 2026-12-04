import { Link } from 'react-router-dom';
import { Card, CardBody } from '@/components/ui/card';
import { Button } from '@/components/ui/button';

export default function NoMatch() {
  return (
    <Card className="h-[400px]">
      <CardBody className="h-full flex flex-col items-center justify-center gap-4">
        <h1 className="text-4xl font-bold">404</h1>
        <p className="text-muted-foreground">Page not found</p>
        <Button asChild>
          <Link to="/">Back to Dashboard</Link>
        </Button>
      </CardBody>
    </Card>
  );
}
