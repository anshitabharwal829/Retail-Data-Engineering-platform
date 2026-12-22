import { configure } from "@testing-library/react";

// findBy*/waitFor wait up to 3 s (default 1 s): busy CI machines are slower than a laptop
configure({ asyncUtilTimeout: 3000 });
