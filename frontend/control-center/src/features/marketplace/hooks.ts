'use client';

import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { platformApi } from '@/lib/platform-api';
import { refreshAfterWrite } from '@/lib/refresh-after-write';
import type {
  ContentPostFields,
  ContentPostUpdate,
  PaginationParams,
  StoreBrandFields,
  StoreProductFields,
  StoreProductUpdate,
  StoreSiteItemFields,
  StoreSiteItemUpdate,
  StoreToolUpdate,
} from '@/lib/platform-api/types';

export const storeKeys = {
  tools: ['store', 'tools'] as const,
  categories: ['store', 'categories'] as const,
  brands: ['store', 'brands'] as const,
  products: ['store', 'products'] as const,
  posts: ['store', 'posts'] as const,
  siteItems: ['store', 'site-items'] as const,
  newsletter: ['store', 'newsletter'] as const,
};

/** A write, then a refresh of its lists and of the audit log. */
function useStoreWrite<V, R>(key: readonly string[], write: (value: V) => Promise<R>) {
  const queryClient = useQueryClient();
  return useMutation({ mutationFn: write, onSuccess: () => refreshAfterWrite(queryClient, [key, ['audit-logs']]) });
}

export const useStoreTools = () => useQuery({ queryKey: storeKeys.tools, queryFn: async () => (await platformApi().listStoreTools()).data });
export const useSaveTool = (id: string) => useStoreWrite(storeKeys.tools, (body: StoreToolUpdate) => platformApi().updateStoreTool(id, body));

export const useCategories = () => useQuery({ queryKey: storeKeys.categories, queryFn: async () => (await platformApi().listStoreCategories()).data });
export const useBrands = () => useQuery({ queryKey: storeKeys.brands, queryFn: async () => (await platformApi().listStoreBrands()).data });

export type GroupKind = 'categories' | 'brands';
export const useSaveGroup = (kind: GroupKind, id: string | null) =>
  useStoreWrite(storeKeys[kind], async (body: Partial<StoreBrandFields>): Promise<unknown> => {
    const api = platformApi();
    if (kind === 'brands') return id ? api.updateStoreBrand(id, body) : api.createStoreBrand(body as StoreBrandFields);
    return id ? api.updateStoreCategory(id, body) : api.createStoreCategory(body as StoreBrandFields);
  });

export const useStoreProducts = (params: PaginationParams) =>
  useQuery({ queryKey: [...storeKeys.products, params], queryFn: () => platformApi().listStoreProducts(params), placeholderData: keepPreviousData });
export const useSaveProduct = (id: string | null) =>
  useStoreWrite(storeKeys.products, (body: StoreProductUpdate) =>
    id ? platformApi().updateStoreProduct(id, body) : platformApi().createStoreProduct(body as StoreProductFields),
  );

export const usePosts = (params: PaginationParams) =>
  useQuery({ queryKey: [...storeKeys.posts, 'list', params], queryFn: () => platformApi().listPosts(params), placeholderData: keepPreviousData });
export const usePost = (id: string) =>
  useQuery({ queryKey: [...storeKeys.posts, 'detail', id], queryFn: async () => (await platformApi().getPost(id)).data, staleTime: 0 });
export const useSavePost = (id: string | null) =>
  useStoreWrite(storeKeys.posts, async (body: ContentPostUpdate) =>
    (await (id ? platformApi().updatePost(id, body) : platformApi().createPost(body as ContentPostFields))).data,
  );
/** Refreshes only the lists: the page of the deleted article must not ask for it again. */
export const useDeletePost = (id: string) => useStoreWrite([...storeKeys.posts, 'list'], () => platformApi().deletePost(id));

export const useSiteItems = () => useQuery({ queryKey: storeKeys.siteItems, queryFn: async () => (await platformApi().listSiteItems()).data });
export const useSaveSiteItem = (id: string | null) =>
  useStoreWrite(storeKeys.siteItems, (body: StoreSiteItemUpdate) =>
    id ? platformApi().updateSiteItem(id, body) : platformApi().createSiteItem(body as StoreSiteItemFields),
  );
export const useDeleteSiteItem = (id: string) => useStoreWrite(storeKeys.siteItems, () => platformApi().deleteSiteItem(id));

export const useNewsletterCount = () => useQuery({ queryKey: storeKeys.newsletter, queryFn: async () => (await platformApi().getNewsletterCount()).data });
