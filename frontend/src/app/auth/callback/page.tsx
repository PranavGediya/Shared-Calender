'use client';

import { useEffect } from 'react';

export default function AuthCallback() {
  useEffect(() => {
    window.location.replace(`/${window.location.search}`);
  }, []);

  return null;
}
