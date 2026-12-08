from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name='PolicyPage',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('slug', models.SlugField(max_length=100, unique=True)),
                ('title', models.CharField(max_length=200)),
                ('body', models.TextField(help_text='Plain text, one paragraph per line break. Only state what is actually true about the store.')),
                ('is_draft', models.BooleanField(default=True, help_text='Draft pages show a banner saying they are not the final policy. Clear this only when the business owner has approved the text.')),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'ordering': ['title'],
            },
        ),
    ]
