from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("themes", "0010_seed_tab_bar_contrast"),
    ]

    operations = [
        migrations.AlterField(
            model_name="decorationitem",
            name="component_type",
            field=models.CharField(
                choices=[
                    ("nav_bar", "导航栏"),
                    ("tab_bar", "底部Tab栏"),
                    ("button", "交互按钮"),
                    ("card", "录音卡片"),
                    ("home_bg", "个人主页背景"),
                    ("avatar_frame", "头像框"),
                    ("comment_bubble", "评论气泡"),
                    ("topic_card", "话题卡片"),
                    ("input_box", "弹窗输入框"),
                ],
                max_length=32,
            ),
        ),
    ]
