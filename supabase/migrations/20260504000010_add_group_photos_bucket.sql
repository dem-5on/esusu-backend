-- Create storage bucket for group photos if it doesn't exist
INSERT INTO storage.buckets (id, name, public) 
VALUES ('group_photos', 'group_photos', true)
ON CONFLICT (id) DO NOTHING;

-- Set up storage policies for the group_photos bucket
-- 1. Allow public read access to all group photos
CREATE POLICY "Group photos are publicly accessible."
ON storage.objects FOR SELECT
USING ( bucket_id = 'group_photos' );

-- 2. Allow authenticated users to upload group photos
CREATE POLICY "Users can upload group photos."
ON storage.objects FOR INSERT
WITH CHECK ( bucket_id = 'group_photos' AND auth.uid() = owner );

-- 3. Allow users to update their own group photos
CREATE POLICY "Users can update their own group photos."
ON storage.objects FOR UPDATE
USING ( bucket_id = 'group_photos' AND auth.uid() = owner );

-- 4. Allow users to delete their own group photos
CREATE POLICY "Users can delete their own group photos."
ON storage.objects FOR DELETE
USING ( bucket_id = 'group_photos' AND auth.uid() = owner );
