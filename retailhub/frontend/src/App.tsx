import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, useEffect } from "react";
import { BrowserRouter, Route, Routes } from "react-router";

import { refreshSession } from "@/api/client";
import { AdminLayout } from "@/components/admin/AdminLayout";
import { Layout } from "@/components/layout/Layout";
import { ProtectedRoute } from "@/components/layout/ProtectedRoute";
import Account from "@/pages/Account";
import CartPage from "@/pages/Cart";
import Checkout from "@/pages/Checkout";
import OrderDetail from "@/pages/OrderDetail";
import OrderHistory from "@/pages/OrderHistory";
import ForgotPassword from "@/pages/auth/ForgotPassword";
import Login from "@/pages/auth/Login";
import Register from "@/pages/auth/Register";
import ResetPassword from "@/pages/auth/ResetPassword";
import Home from "@/pages/Home";
import MyReviews from "@/pages/MyReviews";
import Notifications from "@/pages/Notifications";
import Wishlist from "@/pages/Wishlist";
import NotFound from "@/pages/NotFound";
import Placeholder from "@/pages/Placeholder";
import ProductDetail from "@/pages/ProductDetail";
import ProductList from "@/pages/ProductList";
import Search from "@/pages/Search";

// The admin panel (and its charts) loads only when an admin opens it
const AdminAnalytics = lazy(() => import("@/pages/admin/Analytics"));
const AdminCoupons = lazy(() => import("@/pages/admin/Coupons"));
const AdminCustomerDetail = lazy(() => import("@/pages/admin/CustomerDetail"));
const AdminCustomers = lazy(() => import("@/pages/admin/Customers"));
const AdminDataPlatform = lazy(() => import("@/pages/admin/DataPlatform"));
const AdminPipelineMonitor = lazy(() => import("@/pages/admin/PipelineMonitor"));
const AdminDashboard = lazy(() => import("@/pages/admin/Dashboard"));
const AdminOrderDetail = lazy(() => import("@/pages/admin/OrderDetail"));
const AdminOrders = lazy(() => import("@/pages/admin/Orders"));
const ProductEditor = lazy(() => import("@/pages/admin/ProductEditor"));
const AdminProducts = lazy(() => import("@/pages/admin/Products"));
const AdminReports = lazy(() => import("@/pages/admin/Reports"));

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
});

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="products" element={<ProductList />} />
        <Route path="category/:slug" element={<ProductList />} />
        <Route path="product/:slug" element={<ProductDetail />} />
        <Route path="search" element={<Search />} />
        <Route path="cart" element={<CartPage />} />
        <Route path="login" element={<Login />} />
        <Route path="register" element={<Register />} />
        <Route path="forgot-password" element={<ForgotPassword />} />
        <Route path="reset-password" element={<ResetPassword />} />
        <Route element={<ProtectedRoute />}>
          <Route path="account" element={<Account />} />
          <Route path="checkout" element={<Checkout />} />
          <Route path="orders/:orderNumber" element={<OrderDetail />} />
          <Route path="account/orders" element={<OrderHistory />} />
          <Route path="account/wishlist" element={<Wishlist />} />
          <Route path="account/reviews" element={<MyReviews />} />
          <Route path="account/notifications" element={<Notifications />} />
        </Route>
        <Route element={<ProtectedRoute roles={["admin"]} />}>
          <Route path="admin" element={<AdminLayout />}>
            <Route index element={<AdminDashboard />} />
            <Route path="orders" element={<AdminOrders />} />
            <Route path="orders/:orderNumber" element={<AdminOrderDetail />} />
            <Route path="products" element={<AdminProducts />} />
            <Route path="products/new" element={<ProductEditor />} />
            <Route path="products/:productId" element={<ProductEditor />} />
            <Route path="customers" element={<AdminCustomers />} />
            <Route path="customers/:customerId" element={<AdminCustomerDetail />} />
            <Route path="coupons" element={<AdminCoupons />} />
            <Route path="analytics" element={<AdminAnalytics />} />
            <Route path="data-platform" element={<AdminDataPlatform />} />
            <Route path="pipeline" element={<AdminPipelineMonitor />} />
            <Route path="reports" element={<AdminReports />} />
          </Route>
        </Route>
        <Route element={<ProtectedRoute roles={["seller", "admin"]} />}>
          <Route path="seller/*" element={<Placeholder title="Seller portal" />} />
        </Route>
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  useEffect(() => {
    void refreshSession(); // restore the session from the refresh cookie
  }, []);

  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
